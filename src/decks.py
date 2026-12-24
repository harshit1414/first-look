"""Adding a new deck. Shared by the web page and the Finder right-click action."""

import re
from pathlib import Path

from src import config
from src.config import StageError
from src.intake import check_deck


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", Path(name).stem.lower()).strip("-")[:60] or "deck"


def free_slug(name):
    """A name no earlier deck uses, so nothing gets overwritten."""
    slug, n = slugify(name), 2
    while (config.DECKS / f"{slug}.pdf").exists() or (config.WORK / slug).exists():
        slug, n = f"{slugify(name)}-{n}", n + 1
    return slug


def add_deck(name, data):
    """Save our own copy of a deck and return its short name, or raise StageError."""
    config.DECKS.mkdir(parents=True, exist_ok=True)
    slug = free_slug(name)
    path = config.DECKS / f"{slug}.pdf"
    path.write_bytes(data)
    try:
        check_deck(path)
    except StageError:
        path.unlink()  # only our copy; the original is untouched
        raise
    (config.WORK / slug).mkdir(parents=True, exist_ok=True)
    return slug
