"""The two pages: the result page, and the full research memo (web and Word).

No Claude here. Everything comes from the saved facts, evidence, report and fit,
so the pages can be rebuilt at any time for free. All text is escaped, because
it may come from a deck or a website.
"""

import html
import re
from collections import Counter
from datetime import date
from pathlib import Path

from src.memo import worked_rows
from src.output import LABEL_COLOURS, SourceList, split_cites, to_docx

STYLE = Path(__file__).with_name("report.css")
RESULT, RESEARCH, WORD = "result.html", "full_research.html", "full_research.docx"
FONTS = ('<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700'
         '&amp;family=Space+Grotesk:wght@500;700&amp;display=swap">')

# verdict: (words shown, colour)
VERDICT_SHOWN = {"Strong": ("Strong", "good"), "Promising": ("Promising, not yet proven", "watch"),
                 "Unproven": ("Unproven", "watch"), "Weak": ("Weak", "bad")}
VERDICT_STEPS = ["Weak", "Unproven", "Promising", "Strong"]
FIT_SHOWN = {"Fits": ("Yes, it fits", "good", 2), "Partly fits": ("Partly", "watch", 1),
             "Doesn't fit": ("No, it doesn't fit", "bad", 0), "Unclear": ("Can't tell yet", "none", None)}
FIT_STEPS = ["Doesn't fit", "Partly", "Fits"]
FIT_HEADINGS = {"Fits": "Why it fits your fund", "Partly fits": "Why it only partly fits",
                "Doesn't fit": "Why it doesn't fit your fund", "Unclear": "Why we can't tell if it fits"}
PORTFOLIO = [("conflict", "Conflict check"), ("help", "Can help each other"), ("gap", "Fills a gap"),
             ("concentration", "Concentration")]
EMPTY = ("", "not stated", "not found", "unknown", "none", "n/a", "not in deck")


def esc(text):
    return html.escape(str(text), quote=True)


def anchor(name):
    return "m-" + (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "score")


def long_date(iso):
    try:
        day = date.fromisoformat(iso[:10])
    except (TypeError, ValueError):
        return "not recorded"
    return f"{day.day} {day:%b %Y}"


def refs(ids):
    """A sources list, written the way ids appear inside text."""
    clean = [i.strip("[] ") for i in ids]
    return "".join(f"[{i}]" for i in clean if re.fullmatch(r"[DR]\d+", i))


def rich(text, page=""):
    """Safe HTML: **bold**, and [D3] / [R4] as superscripts that lead to the source."""
    out, previous = [], False
    for words, ref in split_cites(str(text)):
        if ref:
            out.append(("<sup> </sup>" if previous else "") + f'<sup><a href="{page}#src-{ref}">{ref}</a></sup>')
        else:
            out.append(re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc(words)))
        previous = bool(ref)
    return "".join(out)


def shown(fact):
    """(value, cites) for a fact; anything missing reads "Not in deck"."""
    value = fact["value"].strip()
    if value.lower().rstrip(".") in EMPTY:
        return "Not in deck", ""
    return value, refs(fact["sources"])


def claim_label(item):
    """Verified and Contradicted come from the research. The rest says why we don't know."""
    if item["status"] in ("Verified", "Contradicted"):
        return item["status"]
    if item.get("company_only"):
        return "Ask the company"
    return "Couldn't confirm" if item["reached"] else "Not checked"


def claims_checked(facts, evidence):
    """The material claims, as (claim, evidence item), and the ids left unchecked."""
    found = {item["id"]: item for item in evidence["items"]}
    material, skipped = [], []
    for claim in facts["claims"]:
        item = found[claim["id"]]
        if item["materiality"] != "low" or item["reached"]:
            material.append((claim, item))
        else:
            skipped.append(claim)
    return material, skipped


def claim_counts(facts, evidence):
    """How many material claims carry each label."""
    material, _ = claims_checked(facts, evidence)
    return Counter(claim_label(item) for _, item in material)


# label: (words on the pages, colour class)
BUCKETS = {"Verified": ("confirmed", "good"), "Ask the company": ("only the company can show", "ask"),
           "Couldn't confirm": ("looked, couldn't confirm", "amber"), "Not checked": ("not checked", "none"),
           "Contradicted": ("wrong", "bad")}


def quotes(item, sources):
    """The source's own words. Only words we found on the page go in quotation marks."""
    notes = {"reworded": "Not a quote, wording not found on the page: "}
    best = sorted(item["sources"], key=lambda s: (s.get("quote_check") != "exact", not s["independent"]))[:2]
    return " ".join(
        (f"“{s['quote']}”" if s.get("quote_check") == "exact"
         else notes.get(s.get("quote_check"), "Not a quote, page not re-checked: ") + s["quote"]) + sources.cite([s])
        for s in best) or "—"


def cost_text(run):
    if run["billing"] == "api":
        return f"${run['billed_usd']:.2f} on your API key"
    return "$0 on your Claude plan" if not run["billed_usd"] else f"${run['billed_usd']:.2f} on your API key"


# ---------------------------------------------------------------- the full research memo

def source_rows(data, used):
    """[(id, title, url, type, read on, note)] for deck pages used, then every outside source."""
    sources = SourceList(data["evidence"])
    deck = sorted({int(r[1:]) for r in used if r.startswith("D")})
    rows = [(f"D{n}", f"Pitch deck, page {n}", f"{data['deck_href']}#page={n}" if data["deck_href"] else "",
             "Deck (company)", "", "") for n in deck]
    for url, number in sources.numbers.items():
        first = sources.entries[url][0]
        rows.append((f"R{number}", f"{first['title']}, {first['publisher']}, {first['date']}",
                     url if url.startswith(("https://", "http://")) else "",
                     "Independent" if first["independent"] else "Company or investor",
                     long_date(data["facts_as_of"]), sources.note(url)))
    return rows


def memo_sections(data):
    """[(heading, blocks)] for the 13 sections. See output.py for the block kinds."""
    facts, evidence, report, fit = data["facts"], data["evidence"], data["report"], data["fit"]
    sources, profile = SourceList(evidence), data["profile"]
    marks = profile.yardsticks()
    material, skipped = claims_checked(facts, evidence)

    fact_rows = [["Sector", report["sector"], "Our reading", "—"]]
    named = [("Founded", report["founded"]), ("Team", report["team"]), ("Revenue", report["revenue"]),
             ("Customers", report["customers"])]
    named += [(k.capitalize(), report["round"][k]) for k in ("raising", "stage", "valuation", "committed")]
    for name, fact in named:
        value, cites = shown(fact)
        fact_rows.append([name, value, cites or "—", fact["label"] if value != "Not in deck" else "Not found"])
    funds = report["round"]["use_of_funds"]
    fact_rows.append(["Use of funds", ", ".join(f"{u['percent']:.0f}% {u['label']}" for u in funds) or "Not in deck",
                      "[D%d]" % data["funds_page"] if funds and data["funds_page"] else "—",
                      "Company says" if funds else "Not found"])

    label, _ = VERDICT_SHOWN[report["verdict"]]
    step = VERDICT_STEPS.index(report["verdict"]) + 1
    verdict = [("text", f"**{label}** (step {step} of 4: {', '.join(VERDICT_STEPS)})"), ("text", report["verdict_why"]),
               ("callout", f"**Would move up a step if:** {report['moves_up_if']}  **Would move down if:** {report['moves_down_if']}")]

    rules = [[r["rule"], r["this_deal"], r["result"]] for r in fit["rules"]]
    words = {"yes": "Hit", "no": "Not hit", "unclear": "Unclear"}
    rules += [[f"Dealbreaker: {d['dealbreaker']}", d["why"], words[d["hit"]]] for d in fit["dealbreakers"]]
    fit_blocks = [("text", f"**{fit['verdict']}.** {fit['why']}"), ("table", ["Your rule", "This deal", "Result"], rules),
                  ("callout", f"**Suggested next step: {fit['next_step']['action'].lower()}.** {fit['next_step']['reason']}")]
    if fit["questions"]:
        fit_blocks += [("sub", "For your own decision, also ask"), ("list", fit["questions"])]

    portfolio = [[name, f"**{fit['portfolio'][k]['verdict']}.** {fit['portfolio'][k]['detail']}",
                  ", ".join(fit["portfolio"][k]["companies"]) or "—"] for k, name in PORTFOLIO]
    count = len(profile.portfolio)
    portfolio_blocks = [("text", f"Compared only against the companies listed in your profile: {count}."),
                        ("table", ["Check", "Finding", "Companies"], portfolio)]

    scores = [("text", "Each score uses the same 1-3-5 yardstick shown on the result page.")]
    for s in report["scores"]:
        low, mid, high = marks.get(s["criterion"], ("", "", ""))
        shown_score = f"{s['score']} of 5" if s["score"].isdigit() else "Unclear"
        scores += [("sub", f"{s['criterion']}: {shown_score}"), ("text", f"**For:** {s['for_it']}"),
                   ("text", f"**Against:** {s['against']}"), ("text", f"**Would change if:** {s['would_change']}"),
                   ("small", f"Yardstick. 1: {low} 3: {mid} 5: {high}")]

    flags = [[kind, f["title"], f["evidence"]] for kind, key in (("Green", "green_flags"), ("Red", "red_flags"))
             for f in report[key]]

    claim_rows = []
    for claim, item in material:
        found = item["finding"]
        if item["counter_evidence"] and item["counter_evidence"].lower().rstrip(".") != "none found":
            found += f" Other side: {item['counter_evidence']}"
        claim_rows.append([f"{claim['id']}. {claim['text']}[D{claim['page']}]", f"{found}{sources.cite(item['sources'])}",
                           quotes(item, sources), claim_label(item)])
    counts = claim_counts(facts, evidence)
    summary = ", ".join(f"{counts[label]} {words}" for label, (words, _) in BUCKETS.items() if counts[label])
    claim_blocks = [("text", f"All {len(material)} material claims from the deck: {summary}."),
                    ("table", ["Deck claim", "What we found", "Source quote", "Label"], claim_rows)]
    if skipped:
        claim_blocks += [("small", "Not checked, because they wouldn't change the decision:"),
                         ("list", [f"{c['id']}. {c['text']}[D{c['page']}]" for c in skipped])]

    market = report["market"]
    market_blocks = [("text", f"**The deck's figure.** {market['deck_size']}"),
                     ("text", f"**What they can reach.** {market['reachable']}"),
                     ("table", ["Company", "What they do", "Stage", "How this company differs"],
                      [[c["company"], c["what"], c["stage"], c["differs"]] for c in market["competitors"]])]
    if evidence["omissions"]:
        market_blocks += [("sub", "What the deck leaves out"),
                          ("table", ["Type", "What we found"],
                           [[o["kind"].capitalize(), f"{o['finding']}{sources.cite(o['sources'])}"] for o in evidence["omissions"]])]

    number_blocks = worked_blocks(report["worked"])

    questions = [[str(n), f"**{q['question']}**", f"{q['why']} ({', '.join(q['links'])})", q["good_answer"], q["red_flag"]]
                 for n, q in enumerate(report["questions"], start=1)]

    unsure_blocks = [("list", report["could_not_verify"] or ["Nothing further."]),
                     ("small", "Ask about these on the call, or request documents.")]

    how = [("text", f"Claude read the deck, ranked its claims, searched the web for independent evidence "
                    f"({len(evidence['searches'])} searches, {len(evidence['pages'])} pages opened), scored the company on "
                    f"{profile.framework} and then, separately, checked it against your profile. Code opened each cited page "
                    "again to compare the quotes; where a quote isn't word for word, it says so."),
           ("text", "It is a first look, not diligence: it can't see data rooms, call references or check private filings.")]
    how += [("callout", stamp) for stamp in data["stamps"]]

    sections = [
        ("Company and round", [("text", report["description"]), ("table", ["Fact", "Value", "Source", "Label"], fact_rows)]),
        ("Verdict: is it a good company?", verdict),
        ("Verdict: does it fit your fund?", fit_blocks),
        ("Portfolio check", portfolio_blocks),
        (f"{profile.framework} scores, one by one", scores),
        ("Green and red flags", [("table", ["Type", "Flag", "Evidence"], flags)]),
        ("Every claim checked", claim_blocks),
        ("Market and competitors", market_blocks),
        ("The numbers, worked", number_blocks),
        ("Questions for the founder call", [("text", "All 10, ranked. The top 3 are on the result page."),
                                            ("table", ["#", "Question", "Why we ask", "Good answer", "Red flag"], questions)]),
        ("What we could not verify", unsure_blocks),
    ]
    used = set(re.findall(r"\bD\d+\b", " ".join(re.findall(r"\[[^\]]*\]", str(sections) + str(report) + str(fit)))))
    used |= {i.strip("[] ") for _, fact in named for i in fact["sources"] if i.strip("[] ").startswith("D")}
    sections += [("Sources", [("text", "D = deck page. R = outside source, with the date it was read."),
                              ("sources", source_rows(data, used))]),
                 ("How this was made, and its limits", how)]
    return [(f"{n}. {title}", blocks) for n, (title, blocks) in enumerate(sections, start=1)]


def worked_blocks(worked):
    rows = worked_rows(worked)
    blocks = [("sub", worked["title"]), ("text", f"**Formula:** {worked['formula']}"),
              ("table", ["Input", "Value", "Source"],
               [[i["label"], f"{i['value']:,g} {i['unit']}".strip(), i["source"]] for i in worked["inputs"]])]
    if not rows:
        return blocks + [("callout", "The formula couldn't be calculated, so no results are shown."), ("text", worked["note"])]
    key = next(i for i in worked["inputs"] if i["key"] == worked["vary"])
    unit = worked["result_unit"]
    show = lambda value: (f"{value:,.1f}{unit}" if unit == "%" else f"{value:,.1f} {unit}").replace("-0.0", "0.0", 1)
    base = rows[0][1]

    def tone(value):
        worse = base - value if worked["higher_is_better"] else value - base
        if worked["higher_is_better"] and value <= 0:
            return "bad"
        return "good" if worse <= 0 else "bad" if worse > 0.5 * abs(base) else "watch"

    biggest = max(abs(value) for _, value in rows) or 1
    return blocks + [
        ("table", [f"{key['label']} ({key['unit']})", "Where it comes from", worked["result_label"]],
         [[f"{case['value']:,g}", case["basis"], f"**{show(value)}**"] for case, value in rows]),
        ("bars", [(f"{case['value']:,g}", abs(value) / biggest, show(value), tone(value)) for case, value in rows]),
        ("text", worked["note"]),
        ("small", "The results are calculated by code from the inputs above."),
    ]


def block_html(block):
    kind, content = block[0], block[1]
    if kind == "text":
        return f"<p>{rich(content)}</p>"
    if kind == "small":
        return f'<p class="small">{rich(content)}</p>'
    if kind == "sub":
        return f"<h3>{rich(content)}</h3>"
    if kind == "callout":
        return f'<div class="callout">{rich(content)}</div>'
    if kind == "list":
        return "<ul>" + "".join(f"<li>{rich(item)}</li>" for item in content) + "</ul>"
    if kind == "bars":
        return '<div class="bars">' + "".join(
            f'<div><span>{esc(label)}</span><div><i class="{tone}" style="width:{max(share * 100, 1):.1f}%"></i></div><b>{esc(value)}</b></div>'
            for label, share, value, tone in content) + "</div>"
    if kind == "sources":
        rows = "".join(
            f'<tr id="src-{ref}"><td><b>{ref}</b></td><td>'
            + (f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(title)}</a>' if url else esc(title))
            + (f'<div class="small">{esc(note)}</div>' if note else "")
            + f"</td><td>{esc(kind_)}</td><td>{esc(read)}</td></tr>"
            for ref, title, url, kind_, read, note in content)
        return f'<div class="scroll"><table><thead><tr><th>#</th><th>Source</th><th>Type</th><th>Read on</th></tr></thead><tbody>{rows}</tbody></table></div>'
    header, rows = content, block[2]
    if not rows:
        return '<p class="small">None.</p>'
    cell = lambda text: (f'<td class="label" style="color:#{LABEL_COLOURS[text]}">{esc(text)}</td>'
                         if text in LABEL_COLOURS else f"<td>{rich(text)}</td>")
    return ('<div class="scroll"><table><thead><tr>' + "".join(f"<th>{esc(h)}</th>" for h in header) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(cell(c) for c in row) + "</tr>" for row in rows) + "</tbody></table></div>")


def page(title, body_class, body):
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<meta name="referrer" content="no-referrer"><title>{esc(title)}</title>{FONTS}<style>{STYLE.read_text(encoding="utf-8")}</style></head>'
            f'<body class="{body_class}">{body}</body></html>')


def memo_meta(data):
    pages = f"{data['pages']} pages" if data["pages"] else "Pitch deck"
    deck_date = data["facts"].get("basics", {}).get("deck_date", "")
    if deck_date and not deck_date.lower().startswith("not stated"):
        pages += f", {re.sub(r' *[(]deck[^)]*[)]', '', deck_date)}"
    count = len(SourceList(data["evidence"]).numbers)
    return [("Facts as of", long_date(data["facts_as_of"])), ("Deck", pages),
            ("Research", f"{len(data['evidence']['searches'])} searches, {count} sources"),
            ("Scored on", data["profile"].framework)]


def memo_title(data):
    return f"{data['facts']['company']}: full research"


def research_page(data, sections):
    meta = "".join(f"<div><span>{esc(k)}</span><b>{esc(v)}</b></div>" for k, v in memo_meta(data))
    key = "".join(f'<span><b style="color:#{LABEL_COLOURS[name]}">{name}</b>: {meaning}</span>' for name, meaning in (
        ("Verified", "an independent source confirms it"), ("Ask the company", "only its own records or people can show it"),
        ("Couldn't confirm", "searched, not enough either way"), ("Contradicted", "a source shows otherwise"),
        ("Company says", "in the facts table: only the deck or founders"), ("Not found", "in the facts table: nothing found")))
    contents = "".join(f'<div><a href="#s{n}">{esc(title)}</a></div>' for n, (title, _) in enumerate(sections, start=1))
    fund = data["profile"].investor or "your fund"
    notes = "".join(f'<div class="callout warn">{esc(s)}</div>' for s in data["stamps"])
    body = (f'<main><header><div class="kicker"><a href="{RESULT}">← Result page</a><span>First Look · full research · {esc(fund)} · confidential</span></div>'
            f"<h1>{esc(memo_title(data))}</h1><p>The evidence behind every line on the result page, with numbered sources.</p>"
            f'<div class="meta">{meta}</div><div class="callout"><b>How to read the evidence labels</b><div class="key">{key}</div></div>{notes}</header>'
            f'<nav><h3>Contents</h3><div class="contents">{contents}</div></nav>'
            + "".join(f'<section id="s{n}"><h2>{esc(title)}</h2>{"".join(map(block_html, blocks))}</section>'
                      for n, (title, blocks) in enumerate(sections, start=1)) + "</main>")
    return page(memo_title(data), "research", body)


# ---------------------------------------------------------------- the result page

def scale(steps, at, tone):
    return '<div class="scale">' + "".join(
        f'<div class="{"on " + tone if n == at else ""}"><i></i><span>{esc(step)}</span></div>' for n, step in enumerate(steps)) + "</div>"


def result_page(data, slug):
    facts, evidence, report, fit, profile = (data[k] for k in ("facts", "evidence", "report", "fit", "profile"))
    cite = lambda text: rich(text, RESEARCH)
    out = []

    # a) Summary band
    def cell(name, fact):
        value, cites = shown(fact)
        return f"<div><span>{name}</span><b>{esc(value)}{cite(cites)}</b></div>"

    cells = (f"<div><span>Sector</span><b>{esc(report['sector'])}</b></div>" + cell("Founded", report["founded"])
             + cell("Revenue", report["revenue"]) + cell("Customers", report["customers"]))
    money = report["round"]
    funds = [u for u in money["use_of_funds"] if u["percent"] > 0]
    total = sum(u["percent"] for u in funds) or 1
    colours = ["#0f3d2e", "#00a862", "#7fcfa8", "#ffd166", "#e0a100", "#c9d3cd"]
    funds_bar = ('<div class="funds">' + "".join(
        f'<i style="width:{u["percent"] / total * 100:.1f}%;background:{c}"></i>' for u, c in zip(funds, colours)) + "</div>"
        + '<div class="fundkey">' + "".join(
            f'<span><i style="background:{c}"></i>{u["percent"]:.0f}% {esc(u["label"])}</span>' for u, c in zip(funds, colours)) + "</div>"
        if funds else "<b>Not in deck</b>")
    page_ref = f"[D{data['funds_page']}]" if funds and data["funds_page"] else ""
    out.append(f'<div class="band summary"><div class="wrap"><a class="back" href="/">← All decks</a><div class="split">'
               f'<div class="who"><h1>{esc(facts["company"])}</h1><p>{cite(report["description"])}</p><div class="cells">{cells}</div></div>'
               f'<div class="round"><h2>The round</h2><div class="two">{cell("Raising", money["raising"])}{cell("Stage", money["stage"])}'
               f'{cell("Valuation", money["valuation"])}{cell("Committed", money["committed"])}</div>'
               f"<span class=\"caption\">Use of funds{cite(page_ref)}</span>{funds_bar}</div></div></div></div>")

    # b) Our take
    label, tone = VERDICT_SHOWN[report["verdict"]]
    fit_label, fit_tone, fit_at = FIT_SHOWN[fit["verdict"]]
    cards = "".join(
        f'<a class="verdict" href="#{target}"><span>{question}</span><strong class="{t}">{esc(answer)}</strong>{bar}<em>Why? ↓</em></a>'
        for target, question, answer, t, bar in (
            ("why-good", "Is it a good company?", label, tone, scale(VERDICT_STEPS, VERDICT_STEPS.index(report["verdict"]), tone)),
            ("why-fit", "Does it fit your fund?", fit_label, fit_tone, scale(FIT_STEPS, fit_at, fit_tone))))
    bars = "".join(
        f'<a href="#{anchor(s["criterion"])}"><div><b>{esc(s["criterion"])} →</b><span>{s["score"] + " of 5" if s["score"].isdigit() else "Unclear"}</span></div>'
        f'<div class="track"><i style="width:{int(s["score"]) * 20 if s["score"].isdigit() else 0}%"></i></div><p>{esc(s["short"])}</p></a>'
        for s in report["scores"])
    notes = "".join(f'<p class="stamp">{esc(s)}</p>' for s in data["stamps"])
    out.append(f'<div class="band take"><div class="wrap split"><div class="left"><span class="kicker">Our take</span><h2>{esc(report["take"])}</h2>{notes}'
               f'<div class="verdicts">{cards}</div></div><div class="scorecard"><h3>{esc(profile.framework)} score</h3>{bars}'
               '<a class="how" href="#matrix">How these scores are set ↓</a></div></div></div>')

    # c) Four columns
    def flags(title, tone_, items):
        return f'<div><h2 class="{tone_}">{title}</h2>' + "".join(
            f'<div class="item"><b>{esc(f["title"])}</b><p>{cite(f["evidence"])}</p></div>' for f in items) + "</div>"

    questions = "".join(f'<div class="item"><b>“{esc(q["question"])}”</b><p>{esc(q["tests"])}</p></div>' for q in report["questions"][:3])
    counts = claim_counts(facts, evidence)
    right, wrong, total = counts["Verified"], counts["Contradicted"], sum(counts.values())
    shown_buckets = [(counts[label], words, tone_) for label, (words, tone_) in BUCKETS.items()
                     if counts[label] or label in ("Verified", "Contradicted")]
    stack = "".join(f'<i class="{t}" style="flex-grow:{n}"></i>' for n, _, t in shown_buckets if n)
    tally = "".join(f'<span><b class="dot {t}"></b>{n} {esc(words)}</span>' for n, words, t in shown_buckets)
    if counts["Ask the company"]:
        tally += '<p class="small">Ask for proof of these on the call.</p>'
    worst = f'<p class="worst">Wrong: {cite(report["worst_claim_line"])}</p>' if wrong and report["worst_claim_line"] else ""
    check = (f'<div><h2>Claim check</h2><a class="big" href="{RESEARCH}#s7">{right} of {total} confirmed</a><div class="stack">{stack}</div>'
             f'<div class="counts">{tally}</div>{worst}</div>')
    out.append('<div class="wrap columns">' + flags("Green flags", "good", report["green_flags"])
               + flags("Red flags", "bad", report["red_flags"])
               + f'<div><h2>Top questions to ask</h2>{questions}</div>{check}</div>')

    # d) Why
    marks = {"Match": "✓", "Miss": "✗", "Unclear": "?"}
    lines = [f'<li><i>{marks[r["result"]]}</i><span>{cite(r["this_deal"])} <small>({esc(r["rule"])})</small></span></li>' for r in fit["rules"]]
    hit = [d for d in fit["dealbreakers"] if d["hit"] == "yes"]
    open_ = [d for d in fit["dealbreakers"] if d["hit"] == "unclear"]
    if fit["dealbreakers"]:
        lines += [f'<li><i>✗</i><span>Dealbreaker hit: {esc(d["dealbreaker"])}. {cite(d["why"])}</span></li>' for d in hit]
        lines += [f'<li><i>?</i><span>Dealbreaker unclear: {esc(d["dealbreaker"])}. {cite(d["why"])}</span></li>' for d in open_]
        if not hit and not open_:
            lines.append("<li><i>✓</i><span>No dealbreakers hit.</span></li>")
    who = f"{profile.investor}'s profile" if profile.investor else "your fund profile"
    checks = "".join(
        f'<div class="{p["tone"]}"><span>{name}</span><b>{esc(p["verdict"])}</b><p>{cite(p["detail"])}</p></div>'
        for name, p in ((name, fit["portfolio"][k]) for k, name in PORTFOLIO))
    out.append(f'<div class="wrap why"><div id="why-good" class="box {tone}"><h2>Why “{esc(label.lower())}”</h2><p>{cite(report["verdict_why"])}</p>'
               f'<p class="caption">Moves up if: {cite(report["moves_up_if"])}</p></div>'
               f'<div id="why-fit" class="box fitbox {fit_tone}"><h2>{FIT_HEADINGS[fit["verdict"]]}</h2><p>{cite(fit["why"])}</p><ul>{"".join(lines)}</ul>'
               f'<p class="caption">Checked against {esc(who)}.</p></div>'
               f'<div id="why-portfolio" class="box portfolio"><h2>How it sits with your portfolio</h2><div>{checks}</div></div></div>')

    # e) The score table
    yard = profile.yardsticks()
    rows = []
    for s in report["scores"]:
        low, mid, high = yard.get(s["criterion"], ("", "", ""))
        score = f"{s['score']} of 5." if s["score"].isdigit() else "Unclear."
        rows.append(f'<tr id="{anchor(s["criterion"])}"><th>{esc(s["criterion"])}</th><td>{esc(low)}</td><td>{esc(mid)}</td><td>{esc(high)}</td>'
                    f'<td class="deck"><b>{score}</b> {cite(s["evidence"])}</td></tr>')
    out.append(f'<div class="wrap" id="matrix"><h2>How the {esc(profile.framework)} scores are set</h2>'
               '<p class="caption">Each is scored 1 to 5 against the same yardstick for every deck. A 2 or 4 sits between two columns.</p>'
               '<div class="scroll"><table class="matrix"><thead><tr><th></th><th class="bad">1 · weak</th><th class="watch">3 · plausible</th>'
               f'<th class="good">5 · strong</th><th class="deck">This deck</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></div>')

    # f) Actions
    run, step = data["run"], fit["next_step"]
    meta = (f"{run['minutes']:.0f} min · {len(evidence['searches'])} searches · {cost_text(run)} · "
            f"facts as of {long_date(data['facts_as_of'])}")
    out.append(f'<div class="wrap foot"><p class="next"><b>Suggested next step: {esc(step["action"].lower())}.</b> {cite(step["reason"])}</p>'
               f'<div class="actions"><a class="main" href="{RESEARCH}">Read the full research</a><a href="{WORD}" download>Full research (.docx)</a>'
               f'<button id="again" data-slug="{esc(slug)}">Check the fit again</button><span>{esc(meta)}</span></div>'
               '<p class="caption" id="said">Written by an AI from the pitch deck and public sources. Check key figures before relying on them.</p></div>')
    script = """<script>
const again = document.getElementById("again"), said = document.getElementById("said");
if (location.protocol === "file:") { document.querySelector(".back").hidden = true; again.hidden = true; }
again.onclick = async () => {
  again.disabled = true;
  try {
    const data = await (await fetch("/resume/" + again.dataset.slug, { method: "POST" })).json();
    if (data.error) said.textContent = data.error; else location.href = "/";
  } catch { said.textContent = "First Look isn't running. Open it again, then retry."; }
  again.disabled = false;
};
</script>"""
    return page(f"{facts['company']}: First Look", "result", "".join(out) + script)


def render(data, slug, out_dir):
    """Write the result page and the full research memo (web and Word). Return their paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    sections = memo_sections(data)
    result, research, word = out_dir / RESULT, out_dir / RESEARCH, out_dir / WORD
    result.write_text(result_page(data, slug), encoding="utf-8")
    research.write_text(research_page(data, sections), encoding="utf-8")
    urls = {r[0]: r[2] for _, blocks in sections for b in blocks if b[0] == "sources" for r in b[1] if r[2]}
    to_docx(memo_title(data), memo_meta(data), sections, urls).save(word)
    return [result, research, word]
