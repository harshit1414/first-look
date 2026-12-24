"""Stage 0: check the deck before spending any money on it."""

from pathlib import Path

from pypdf import PdfReader

from src.config import StageError

MAX_PAGES = 600
# The API accepts requests under 32 MB. A PDF is sent as base64 text, which is
# a third bigger than the file, so the PDF itself can be about 24 MB at most.
MAX_REQUEST_BYTES = 32_000_000


def check_deck(path):
    """Return the number of pages, or raise StageError saying what's wrong."""
    path = Path(path)
    if not path.is_file():
        raise StageError(f"No file found at {path}.")

    with path.open("rb") as f:
        if f.read(5) != b"%PDF-":
            raise StageError(f"{path.name} is not a PDF.")

    size = path.stat().st_size
    if size * 4 / 3 >= MAX_REQUEST_BYTES:
        raise StageError(
            f"{path.name} is {size / 1e6:.0f} MB. The limit is about 24 MB; compress it first."
        )

    try:
        pages = len(PdfReader(path).pages)
    except Exception as error:  # pypdf raises many kinds of error on bad files
        raise StageError(f"{path.name} can't be opened; it may be damaged or locked.") from error
    if not 1 <= pages <= MAX_PAGES:
        raise StageError(f"{path.name} has {pages} pages. The limit is 1 to {MAX_PAGES}.")
    return pages
