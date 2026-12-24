"""A small web page for the workflow: drop in a deck, get the result back.

Start it by double-clicking "Start First Look.command", or with:

    .venv/bin/python -m src.app

It runs only on this Mac (address 127.0.0.1), so no one else can open it. Each
deck is run as a separate program, exactly as if you had typed the command.
"""

import json
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.routing import Route

from src import config, fund, profile as profiles, settings
from src.billing_guard import BillingGuardError
from src.config import StageError
from src.decks import add_deck
from src.report import RESEARCH, RESULT, WORD

HOST, PORT = "127.0.0.1", int(os.environ.get("FIRST_LOOK_PORT", 8765))
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
MAX_UPLOAD = 32_000_000
PAGES = (RESULT, RESEARCH, WORD)

running = {}  # the deck being worked on now: {"slug": ..., "process": ...}


def busy():
    return bool(running) and running["process"].poll() is None


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def next_stage(slug):
    """Where to pick up again, so finished stages aren't paid for twice."""
    work = config.WORK / slug
    if (work / "report.json").is_file():
        return 5  # the report is finished, so only the fit is checked again
    if not (work / "facts.json").is_file():
        return 1
    return 3 if read_json(work / "evidence.json").get("ending") in ("success", "partial") else 2


def start(slug):
    work = config.WORK / slug
    work.mkdir(parents=True, exist_ok=True)
    stage = next_stage(slug)
    command = [sys.executable, "-u", "-m", "src.run", str(config.DECKS / f"{slug}.pdf"), "--from-stage", str(stage)]
    with (work / "progress.txt").open("w") as progress:
        process = subprocess.Popen(command, cwd=config.PROJECT, stdout=progress, stderr=subprocess.STDOUT)
    running.update(slug=slug, process=process)


def describe(slug):
    """What the page shows for one deck."""
    log = read_json(config.WORK / slug / "run_log.json")
    cost = log.get("billed_total_usd") or log.get("billed_usd")
    name = log.get("company") or read_json(config.WORK / slug / "facts.json").get("company") or slug
    out = config.OUTPUTS / slug
    deck = {"slug": slug, "name": name, "state": "stopped", "detail": "", "company": log.get("company_verdict"),
            "fit": log.get("fit_verdict"), "has_result": (out / RESULT).is_file(),
            "billed": f"${cost:.2f} billed to your API key" if cost else ""}
    if busy() and running["slug"] == slug:
        path = config.WORK / slug / "progress.txt"
        lines = [line for line in path.read_text(errors="replace").splitlines() if line.startswith("Stage")]
        return {**deck, "state": "running", "detail": lines[-1] if lines else "Starting"}
    if log.get("verdict"):
        return {**deck, "state": "done", "detail": log.get("error") or ""}
    state = "paused" if log.get("ending") == "paused" else "stopped"
    return {**deck, "state": state, "detail": log.get("error") or "This run didn't finish."}


def list_decks():
    """Every deck run so far, newest first."""
    paths = [p for p in config.DECKS.glob("*.pdf") if (config.WORK / p.stem).is_dir()]
    paths.sort(key=lambda p: (config.WORK / p.stem).stat().st_mtime, reverse=True)
    return [describe(p.stem) for p in paths]


def refusal(request):
    """Block other websites open in the browser from using this page."""
    if request.headers.get("host") not in ALLOWED_HOSTS:
        return "Unknown address."
    origin = request.headers.get("origin")
    if request.method == "POST" and (origin or "").removeprefix("http://") not in ALLOWED_HOSTS:
        return "Requests must come from this page."
    return None


def guarded(handler):
    async def check_first(request):
        if reason := refusal(request):
            return JSONResponse({"error": reason}, status_code=403)
        return await handler(request)
    return check_first


async def home(request):
    return HTMLResponse((config.PROJECT / "src" / "app.html").read_text(encoding="utf-8"))


async def decks(request):
    return JSONResponse({"busy": busy(), "decks": list_decks(), "settings": {
        "billing": settings.billing(), "key_saved": settings.key_saved(),
        "plan_choice": settings.PLAN_CHOICE if settings.allow_plan() else None,
    }, "profile": saved.model_dump() if (saved := profiles.load()) else None,
        "frameworks": {name: {"explanation": f["explanation"], "criteria": [c.name for c in f["criteria"]]}
                       for name, f in profiles.FRAMEWORKS.items()}})


def no_key():
    if settings.billing() == "api" and not settings.key_saved():
        return JSONResponse({"error": "Save your API key on the page first."}, status_code=400)
    return None


def not_ready():
    """Why a run can't start now, as a response, or None."""
    if busy():
        return JSONResponse({"error": "One deck is already running. Wait for it to finish."}, status_code=409)
    if not profiles.load():
        return JSONResponse({"error": "Tell us how you invest first."}, status_code=400)
    return no_key()


async def read_fund(request):
    """Draft a profile from a website, document or notes. Nothing is saved yet."""
    if problem := no_key():
        return problem
    async with request.form(max_part_size=MAX_UPLOAD) as form:
        doc = form.get("doc")
        pdf = await doc.read() if getattr(doc, "filename", None) else b""
        url, notes = str(form.get("url") or ""), str(form.get("notes") or "")
    if pdf and (not pdf.startswith(b"%PDF-") or len(pdf) > MAX_UPLOAD * 3 // 4):
        return JSONResponse({"error": "The document must be a PDF under about 24 MB."}, status_code=400)
    try:
        draft, pages, _ = await run_in_threadpool(fund.draft_profile, url, notes, pdf, settings.billing())
    except (StageError, BillingGuardError) as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    return JSONResponse({"draft": draft, "pages": pages, "site_failed": bool(url.strip()) and not pages})


async def save_profile(request):
    """Save the profile the investor has checked."""
    try:
        data = await request.json()
        old = profiles.load()
        if data.get("framework") == "Your own":
            text = str(data.get("own_text") or "").strip()
            if len(text) < 20:
                return JSONResponse({"error": "Describe in a few sentences how you evaluate deals."}, status_code=400)
            if old and old.own_text == text and old.own_criteria:
                data["own_criteria"] = [c.model_dump() for c in old.own_criteria]
            else:
                if problem := no_key():
                    return problem
                found = await run_in_threadpool(fund.read_criteria, text, settings.billing())
                data["own_criteria"] = [c.model_dump() for c in found]
        saved = profiles.Profile.model_validate(data)
    except (ValueError, ValidationError):
        return JSONResponse({"error": "Something in the form isn't filled in correctly. Choose how you score deals."}, status_code=400)
    except (StageError, BillingGuardError) as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    profiles.save(saved)
    return JSONResponse({"profile": saved.model_dump()})


async def save_settings(request):
    """Save the payment choice, and a key if one was typed. The key is never sent back."""
    async with request.form() as form:
        key, mode = str(form.get("key") or ""), form.get("billing")
    try:
        if key:
            await run_in_threadpool(settings.save_key, key)
        if mode in ("api", "subscription"):
            settings.save_billing(mode)
    except BillingGuardError as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    return JSONResponse({"saved": True})


async def upload(request):
    if problem := not_ready():
        return problem
    if int(request.headers.get("content-length") or 0) > MAX_UPLOAD:
        return JSONResponse({"error": "That file is too big. The limit is about 24 MB."}, status_code=413)
    async with request.form() as form:
        file = form.get("deck")
        if not getattr(file, "filename", None):
            return JSONResponse({"error": "Choose a PDF first."}, status_code=400)
        try:
            slug = add_deck(file.filename, await file.read())
        except StageError as error:
            return JSONResponse({"error": str(error)}, status_code=400)
    start(slug)
    return JSONResponse({"slug": slug})


async def resume(request):
    slug = request.path_params["slug"]
    if slug not in [d["slug"] for d in list_decks()]:
        return JSONResponse({"error": "No such deck."}, status_code=404)
    if problem := not_ready():
        return problem
    start(slug)
    return JSONResponse({"slug": slug})


def known(slug):
    return slug in [d["slug"] for d in list_decks()]


async def output(request):
    """A finished page, or the Word export."""
    slug, name = request.path_params["slug"], request.path_params["name"]
    path = config.OUTPUTS / slug / name
    if name not in PAGES or not known(slug) or not path.is_file():
        return JSONResponse({"error": "No such file."}, status_code=404)
    return FileResponse(path, filename=f"{slug}_{name}" if name == WORD else None)


async def deck_pdf(request):
    """The deck itself, for the page links in the research."""
    slug = request.path_params["slug"]
    path = config.DECKS / f"{slug}.pdf"
    if not known(slug) or not path.is_file():
        return JSONResponse({"error": "No such file."}, status_code=404)
    return FileResponse(path, media_type="application/pdf")


app = Starlette(routes=[
    Route("/", guarded(home)),
    Route("/decks", guarded(decks)),
    Route("/upload", guarded(upload), methods=["POST"]),
    Route("/profile/read", guarded(read_fund), methods=["POST"]),
    Route("/profile", guarded(save_profile), methods=["POST"]),
    Route("/settings", guarded(save_settings), methods=["POST"]),
    Route("/resume/{slug}", guarded(resume), methods=["POST"]),
    Route("/outputs/{slug}/{name}", guarded(output)),
    Route("/data/decks/{slug}.pdf", guarded(deck_pdf)),
])


def main():
    threading.Timer(1, webbrowser.open, [f"http://{HOST}:{PORT}"]).start()
    print(f"First Look is open at http://{HOST}:{PORT}. Keep this window open while it works.")
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
