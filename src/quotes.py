"""Check every quote against the live web page. Plain code, no Claude.

The web tool shows the agent a summary of a page, so a "quote" can come back
slightly reworded. Here we open each page ourselves and look for the exact words.
"""

import html
import io
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from pypdf import PdfReader

MAX_BYTES = 30_000_000
BROWSER = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Safari/605.1.15"


def squash(text):
    """Lower-case with punctuation and spacing removed, so layout can't hide a match."""
    return re.sub(r"\W+", "", text.lower())


def fetch_text(url):
    """Return the words on a page, or None if it can't be opened."""
    address = urllib.parse.quote(url, safe=":/?#[]@!$&'()*+,;=%~")
    request = urllib.request.Request(address, headers={"User-Agent": BROWSER})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read(MAX_BYTES)
        if body.startswith(b"%PDF-"):
            return " ".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(body)).pages)
    except Exception:  # blocked, offline, damaged PDF... all mean "couldn't check"
        return None
    text = re.sub(r"(?is)<style.*?</style>", " ", body.decode("utf-8", "replace"))
    return html.unescape(re.sub(r"<[^>]+>", " ", text))


def check_quotes(evidence, fetch=fetch_text):
    """Label each source's quote: exact, reworded, or not checked."""
    sources = [s for entry in [*evidence["items"], *evidence["omissions"]] for s in entry["sources"]]
    urls = list({s["url"] for s in sources})
    with ThreadPoolExecutor(8) as pool:
        pages = dict(zip(urls, pool.map(fetch, urls)))
    for s in sources:
        page = pages[s["url"]]
        if not page or not page.strip():  # some pages come back blank without a browser
            s["quote_check"] = "not checked"
        else:
            s["quote_check"] = "exact" if squash(s["quote"]) and squash(s["quote"]) in squash(page) else "reworded"
    return evidence
