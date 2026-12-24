"""Run the workflow on a PDF picked in Finder, then open the result.

The "First Look" right-click action calls this in the background, so it
talks to you through macOS notifications. Full details go to
work/<deck name>/launcher.log.

    .venv/bin/python -m src.launch "/path/to/deck.pdf" [--dry-run]

--dry-run does everything except run the workflow, so it uses no Claude.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from src import config, profile as profiles
from src.config import StageError
from src.decks import add_deck
from src.report import RESULT


def notify(message):
    # The text is passed as an argument, so a file name can't run as a script.
    script = 'on run argv\ndisplay notification (item 1 of argv) with title "First Look"\nend run'
    subprocess.run(["osascript", "-e", script, message], check=False)


def launch(pdf, dry_run=False):
    """Return True if the result was written."""
    if not profiles.load():
        notify("Open the First Look page once to say how you invest, then try again.")
        return False
    pdf = Path(pdf)
    try:
        slug = add_deck(pdf.name, pdf.read_bytes())
    except (StageError, OSError) as error:
        notify(f"Couldn't start: {error}")
        return False

    notify(f"Working on {slug}. This takes roughly 10 to 15 minutes.")
    work = config.WORK / slug
    command = [sys.executable, "-u", "-m", "src.run", str(config.DECKS / f"{slug}.pdf")]
    with (work / "launcher.log").open("w") as log:
        if dry_run:
            log.write(f"Dry run. Would have run: {command}\n")
        else:
            subprocess.run(command, cwd=config.PROJECT, stdout=log, stderr=subprocess.STDOUT, check=False)
    if dry_run:
        notify(f"Dry run finished for {slug}. Claude was not used.")
        return False

    try:
        result = json.loads((work / "run_log.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        result = {}
    if result.get("ending") == "paused":
        notify(f"{slug} paused. {result['error']}. Open the First Look page to continue anyway.")
        return False
    if not result.get("verdict"):
        last_line = (work / "launcher.log").read_text(encoding="utf-8").strip().splitlines()[-1:]
        notify(f"{slug} stopped: {result.get('error') or ''.join(last_line) or 'see launcher.log'}")
        return False
    notify(f"{slug}: {result['verdict']}" + (" (needs review)" if result.get("error") else ""))
    subprocess.run(["open", str(config.OUTPUTS / slug / RESULT)], check=False)
    return True


def main():
    parser = argparse.ArgumentParser(description="Run First Look on PDFs from Finder")
    parser.add_argument("pdfs", nargs="+")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    for pdf in args.pdfs:  # one after another, to stay within the plan's limit
        launch(pdf, args.dry_run)


if __name__ == "__main__":
    main()
