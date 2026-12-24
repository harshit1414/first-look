"""Sources, and the Word export of the full research memo.

The memo is a list of (heading, blocks) pairs built in report.py. The web page
and the Word file are both made from that one list, so they can't disagree.

A block is one of:
    ("text", words)            a paragraph; **bold** and [D3] / [R4] ids work
    ("small", words)           a muted note
    ("callout", words)         a shaded box
    ("sub", words)             a small heading
    ("list", [words, ...])
    ("table", header, rows)
    ("bars", [(label, share 0-1, shown, tone), ...])
    ("sources", [(id, title, url, type, read on, note), ...])
"""

import re

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

FOREST, GREY = "0F3D2E", "5B635E"
LABEL_COLOURS = {
    "Verified": "0B7A47", "Ask the company": "2B5C8A", "Couldn't confirm": "9A6A00", "Not checked": "5B635E", "Company says": "5B635E", "Not found": "9A6A00", "Contradicted": "B3261E",
    "Match": "0B7A47", "Not hit": "0B7A47", "Miss": "B3261E", "Hit": "B3261E", "Unclear": "9A6A00",
    "Green": "0B7A47", "Red": "B3261E",
}
BAR_COLOURS = {"good": "00A862", "watch": "E0A100", "bad": "D64545"}

CITES = re.compile(r"\[\s*([DR]\d+(?:\s*[,;]\s*[DR]\d+)*)\s*\]")


def split_cites(text):
    """[("words", None), ("", "D3"), ...] in reading order."""
    parts, end = [], 0
    for match in CITES.finditer(text):
        parts.append((text[end:match.start()].rstrip(), None))
        parts += [("", ref) for ref in re.findall(r"[DR]\d+", match.group(1))]
        end = match.end()
    return parts + [(text[end:], None)]


class SourceList:
    """Every web page in the evidence, numbered once, in a fixed order: R1, R2..."""

    def __init__(self, evidence):
        self.entries = {}
        for entry in [*evidence["items"], *evidence["omissions"]]:
            for s in entry["sources"]:
                self.entries.setdefault(s["url"], []).append(s)
        self.numbers = {url: n for n, url in enumerate(self.entries, start=1)}

    def ids(self, sources):
        return [f"R{n}" for n in sorted({self.numbers[s["url"]] for s in sources})]

    def cite(self, sources):
        return "".join(f"[{i}]" for i in self.ids(sources))

    def urls(self):
        return {f"R{n}": url for url, n in self.numbers.items()}

    def note(self, url):
        """A warning about how well we checked this page, or an empty string."""
        citations = self.entries[url]
        notes = []
        if not any(x["page_opened"] for x in citations):
            notes.append("seen in search results only; page not opened")
        checks = {c.get("quote_check") for c in citations}
        if "reworded" in checks:
            notes.append("a quote from here isn't word for word")
        elif "not checked" in checks:
            notes.append("page couldn't be re-checked")
        return "; ".join(notes)

    def detail(self):
        """What the report writer needs to know about each source."""
        return [
            {"id": f"R{self.numbers[url]}", "title": s[0]["title"], "publisher": s[0]["publisher"], "date": s[0]["date"],
             "independent": s[0]["independent"], "page_opened": any(x["page_opened"] for x in s),
             "quotes": sorted({x["quote"] for x in s})}
            for url, s in self.entries.items()
        ]


def add_link(paragraph, url, text, superscript=False):
    """A clickable link; python-docx has no helper for one."""
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True))
    run = paragraph.add_run(text)
    run.font.color.rgb = RGBColor.from_string("0B7A47")
    run.font.superscript = superscript
    link.append(run._r)
    paragraph._p.append(link)


def add_text(paragraph, text, urls, bold=False, colour=None, size=None):
    """Write text into Word: **bold**, and source ids as linked superscripts."""
    previous_was_ref = False
    for words, ref in split_cites(text):
        if ref:
            if previous_was_ref:
                paragraph.add_run(" ").font.superscript = True
            if ref in urls:
                add_link(paragraph, urls[ref], ref, superscript=True)
            else:
                paragraph.add_run(ref).font.superscript = True
        else:
            for n, part in enumerate(re.split(r"\*\*(.+?)\*\*", words)):
                if part:
                    run = paragraph.add_run(part)
                    run.bold = bold or n % 2 == 1
                    if colour:
                        run.font.color.rgb = RGBColor.from_string(colour)
                    if size:
                        run.font.size = Pt(size)
        previous_was_ref = bool(ref)


def shade(cell, colour):
    fill = OxmlElement("w:shd")
    fill.set(qn("w:val"), "clear")
    fill.set(qn("w:fill"), colour)
    cell._tc.get_or_add_tcPr().append(fill)


def column_shares(rows):
    """Give wordier columns more room. Square roots stop one column taking it all."""
    sizes = [max(sum(len(cell) for cell in column) / len(column), 12) ** 0.5 for column in zip(*rows)]
    return [size / sum(sizes) for size in sizes]


def add_table(doc, header, rows, urls, width):
    table = doc.add_table(rows=0, cols=len(header), style="Light List Accent 1")
    table.autofit = False
    widths = [int(width * share) for share in column_shares([header, *rows])]
    for column, size in zip(table.columns, widths):
        column.width = size
    for n, cells in enumerate([header, *rows]):
        for cell, text, size in zip(table.add_row().cells, cells, widths):
            cell.width = size
            colour = LABEL_COLOURS.get(text) if n else None
            add_text(cell.paragraphs[0], text, urls, bold=bool(colour), colour=colour, size=9)


def to_docx(title, meta, sections, urls):
    """meta is a list of (label, value). Returns a python-docx Document, A4 portrait."""
    doc = Document()
    doc.styles["Normal"].font.name = "Inter"
    doc.styles["Normal"].font.size = Pt(10.5)
    for level in (0, 1, 2):
        style = doc.styles["Title" if level == 0 else f"Heading {level}"]
        style.font.name, style.font.color.rgb = "Space Grotesk", RGBColor.from_string(FOREST)
    page = doc.sections[0]
    page.page_width, page.page_height = 7560310, 10692130  # A4
    page.left_margin = page.right_margin = 620000
    width = page.page_width - page.left_margin - page.right_margin

    doc.add_heading(title, level=0)
    add_table(doc, [label for label, _ in meta], [[value for _, value in meta]], urls, width)
    add_text(doc.add_paragraph(), "**Contents:** " + "  ·  ".join(heading for heading, _ in sections), urls, size=9)
    for heading, blocks in sections:
        doc.add_heading(heading, level=1)
        for block in blocks:
            kind, content = block[0], block[1]
            if kind == "text":
                add_text(doc.add_paragraph(), content, urls)
            elif kind == "small":
                add_text(doc.add_paragraph(), content, urls, colour=GREY, size=9)
            elif kind == "sub":
                doc.add_heading(content, level=2)
            elif kind == "callout":
                box = doc.add_table(rows=1, cols=1).rows[0].cells[0]
                shade(box, "F3F5F4")
                add_text(box.paragraphs[0], content, urls)
            elif kind == "list":
                for item in content:
                    add_text(doc.add_paragraph(style="List Bullet"), item, urls)
            elif kind == "table":
                if block[2]:
                    add_table(doc, content, block[2], urls, width)
                else:
                    doc.add_paragraph("None.")
            elif kind == "sources":
                table = doc.add_table(rows=1, cols=4, style="Light List Accent 1")
                for cell, head in zip(table.rows[0].cells, ("#", "Source", "Type", "Read on")):
                    add_text(cell.paragraphs[0], head, urls, size=9)
                for ref, title, url, kind_, read, note in content:
                    cells = table.add_row().cells
                    for cell, text in zip(cells, (ref, "", kind_, read)):
                        add_text(cell.paragraphs[0], text, urls, size=9)
                    if url:
                        add_link(cells[1].paragraphs[0], url, title)
                    else:
                        cells[1].paragraphs[0].add_run(title)
                    if note:
                        add_text(cells[1].add_paragraph(), note, urls, colour=GREY, size=8)
                for row in table.rows:
                    for cell, share in zip(row.cells, (0.08, 0.6, 0.18, 0.14)):
                        cell.width = int(width * share)
            elif kind == "bars":
                for label, share, shown, tone in content:
                    paragraph = doc.add_paragraph()
                    paragraph.paragraph_format.space_after = Pt(2)
                    paragraph.add_run(f"{label}  ").font.size = Pt(9)
                    bar = paragraph.add_run("\u2588" * max(1, round(share * 30)))
                    bar.font.color.rgb = RGBColor.from_string(BAR_COLOURS[tone])
                    paragraph.add_run(f"  {shown}").font.size = Pt(9)
    return doc
