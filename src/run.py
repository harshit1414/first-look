"""Run the workflow on one deck. Code, not the model, decides the order.

    .venv/bin/python -m src.run data/decks/newco.pdf

Uses the payment choice saved on the page and the model set for each stage in
config.py.
Options:
  --from-stage 2   reuse the saved facts.json and start at research. If the last
                   research run was interrupted, it continues from there
  --from-stage 3   reuse the saved research too, and start at the report
  --from-stage 5   keep the report and only check again whether it fits you
  --model sonnet   use one model (sonnet or opus) for every stage
  --billing api    use the API key for this run

Stages: 0 intake check, 1 extract, 2 research, 3 draft, 4 self-check, 5 fit and pages.
After stage 1 a run pauses if the deck hits one of your dealbreakers.
Results go in folders named after the deck file (newco.pdf -> newco).
"""

import argparse
import fcntl
import json
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from src import config, profile as profiles, settings
from src.billing_guard import BILLING_MODES, BillingGuardError
from src.claude import start_budget
from src.config import StageError
from src.extract import extract, load_facts, read_basics
from src.fit import check_fit
from src.intake import check_deck
from src.memo import draft, load_report, save_report
from src.rank import load_priorities, rank, with_proof
from src.report import render
from src.sums import apply_sums
from src.verify import verify_wrong
from src.research import load_evidence, research
from src.selfcheck import cite_items, drop_unknown_ids, drop_wrong_worst_claim, known_ids, grade, in_plain_words, must_problems


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def count_statuses(evidence):
    """How many hypotheses and claims ended with each status."""
    def label(item):
        return item["status"] if item["reached"] or item["materiality"] == "low" else "Not reached"
    return {
        group: dict(Counter(label(i) for i in evidence["items"] if i["id"].startswith(letter)))
        for group, letter in (("hypotheses", "H"), ("claims", "C"))
    }


def minutes_between(log):
    try:
        start, end = (datetime.fromisoformat(log[k]) for k in ("started", "finished"))
    except (KeyError, TypeError, ValueError):
        return 0.0
    return (end - start).total_seconds() / 60


def run(deck, model=None, billing="subscription", from_stage=1):
    """Run every stage, always save run_log.json, and return the log."""
    slug = re.sub(r"[^a-z0-9]+", "-", Path(deck).stem.lower()).strip("-") or "deck"
    work_dir = config.WORK / slug
    work_dir.mkdir(parents=True, exist_ok=True)

    log = {
        "deck": str(deck), "billing": billing, "started": now(), "finished": None,
        "ending": "stopped", "error": "This run didn't finish.", "billed_usd": 0.0, "stages": {}, "outputs": [],
    }
    out_dir, log_file = config.OUTPUTS / slug, work_dir / "run_log.json"
    # What earlier attempts at this deck cost, so the page can show the total.
    try:
        previous = json.loads(log_file.read_text())
    except (OSError, ValueError):
        previous = {}
    log["billed_before_usd"] = previous.get("billed_total_usd", 0.0)
    minutes_before = previous.get("minutes_total") or minutes_between(previous)
    log["minutes_total"] = round(minutes_before, 1)  # kept even if this attempt fails early
    log["billed_total_usd"] = log["billed_before_usd"]
    log_file.write_text(json.dumps(log, indent=2), encoding="utf-8")
    start_budget(config.MAX_USD_PER_DECK)

    def run_stage(name, function, *args):
        """Run one Claude stage and log its model and usage, even if it fails."""
        stage_model = model or config.STAGE_MODELS[name]
        entry = log["stages"][name] = {"model": config.MODELS[stage_model], "usage": None}
        try:
            answer, entry["usage"] = function(*args, stage_model, billing, work_dir)
            return answer
        except StageError as error:
            entry["usage"] = error.usage
            raise

    def finish(report, stamps, facts_as_of):
        """Stage 5: check the fit, then write both pages and the Word export."""
        print("Stage 5: checking whether it fits you")
        fit = run_stage("fit", check_fit, facts, evidence, report, profile)
        spent = sum(s["usage"]["api_price_usd"] for s in log["stages"].values() if s["usage"])
        log["minutes_total"] = round(minutes_before + minutes_between({**log, "finished": now()}), 1)
        funds_page = re.search(r"pp?\.? ?(\d+)", facts["use_of_funds"])
        has_deck = (config.DECKS / f"{slug}.pdf").is_file()
        data = {
            "facts": facts, "evidence": with_proof(work_dir, facts, evidence), "report": report, "fit": fit, "profile": profile,
            "stamps": stamps, "facts_as_of": facts_as_of, "pages": pages,
            "funds_page": int(funds_page.group(1)) if funds_page else None,
            # Relative, so the link works from disk and from the First Look page.
            "deck_href": f"../../data/decks/{slug}.pdf" if has_deck else "",
            "run": {"minutes": log["minutes_total"], "billing": billing,
                    "billed_usd": log["billed_before_usd"] + (spent if billing == "api" else 0.0)},
        }
        log["outputs"] += [str(path) for path in render(data, slug, out_dir)]
        log["company_verdict"], log["fit_verdict"] = report["verdict"], fit["verdict"]
        log["verdict"] = f"Good company? {log['company_verdict']}. Fits you? {log['fit_verdict']}."
        log["scores"] = {s["criterion"]: s["score"] for s in report["scores"]}
        log["ending"], log["error"] = "partial" if stamps else "success", "; ".join(stamps) or None

    try:
        profile = profiles.require()
        log["profile"] = {"investor": profile.investor, "framework": profile.framework}
        print(f"Stage 0: checking {deck}")
        pages = check_deck(deck)
        if from_stage == 1:
            print(f"Stage 1: reading {pages} pages (a minute or two)")
            facts = run_stage("extract", extract, deck, profile)
            hits = [d for d in facts["dealbreakers"] if d["hit"] == "yes"]
            if hits:  # ask before spending on research
                log["ending"] = "paused"
                log["error"] = "Dealbreaker: " + "; ".join(f"{d['dealbreaker']} ({d['why']})" for d in hits)
                return log
        else:
            facts = load_facts(work_dir)

        log["company"] = facts["company"]
        # A deck read by an older version lacks the basics shown at the top of the result page.
        saved_facts = json.loads((work_dir / "facts.json").read_text(encoding="utf-8"))
        if "basics" not in saved_facts:
            print("Stage 1: reading the company basics from the deck")
            facts = run_stage("basics", read_basics, deck, facts)

        if from_stage == 5:
            evidence, saved = load_evidence(work_dir), load_report(work_dir)
            log["statuses"] = count_statuses(evidence)
            finish(saved["report"], saved["stamps"], saved["facts_as_of"])
            return log

        if from_stage <= 2:
            print("Stage 2: ranking claims, then researching on the web (several minutes)")
            # A fresh deck reading can renumber the claims, so rank again after stage 1.
            priorities = load_priorities(work_dir, facts) if from_stage == 2 else None
            priorities = priorities or run_stage("rank", rank, facts)
            evidence = run_stage("research", research, facts, priorities)
            log["stages"]["research"].update(
                searches=len(evidence["searches"]), pages_opened=len(evidence["pages"]),
                blocked_calls=evidence["blocked"], sendbacks=evidence.get("sendbacks", []),
                focused_passes={i["id"]: i["focus"] for i in evidence["items"] if i.get("focus")},
            )
        else:
            evidence = load_evidence(work_dir)
        evidence = apply_sums(facts, evidence)  # the deck's own arithmetic, redone in code
        if any(i["status"] == "Contradicted" for i in evidence["items"]):
            print("Stage 2: checking again every claim about to be called wrong")
            evidence = run_stage("verify", verify_wrong, facts, evidence, deck)
        (work_dir / "evidence.json").write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
        log["statuses"] = count_statuses(evidence)
        if evidence["ending"] == "interrupted":
            raise StageError(
                f"Research was cut off: {evidence['reason']}. What it found is saved. "
                "Run again with --from-stage 2 to continue."
            )
        stamps = []
        if evidence["ending"] == "partial":
            stamps.append(f"INCOMPLETE: research fell short ({evidence['reason']})")
        # When the research was done, not when the pages were written.
        saved_on = date.fromtimestamp((work_dir / "evidence.json").stat().st_mtime) \
            if (work_dir / "evidence.json").is_file() else date.today()
        facts_as_of = evidence.get("date") or saved_on.isoformat()

        print("Stage 3: writing the report")
        report = cite_items(run_stage("draft", draft, facts, evidence, profile, None, None), facts, evidence)

        print("Stage 4: checking the report")
        problems = must_problems(facts, evidence, profile, report, pages)
        grades = run_stage("check", grade, report, facts, evidence)
        fixes = problems + [f"Checklist {g['item']}: {g['fix']}" for g in grades if not g["passed"]]
        log["self_check"] = {"must_failed_first_draft": problems, "should": grades, "revised": bool(fixes)}
        if fixes:
            print(f"Stage 4: revising once to fix {len(fixes)} problems")
            report = cite_items(run_stage("revise", draft, facts, evidence, profile, report, fixes), facts, evidence)
            problems = must_problems(facts, evidence, profile, report, pages)
        known = known_ids(evidence, pages)
        repaired = drop_wrong_worst_claim(drop_unknown_ids(report, known), evidence)
        if repaired != report:
            log["self_check"]["repaired"] = [p for p in problems if "source ids don't exist" in p or "worst_claim" in p]
            report = repaired
            problems = must_problems(facts, evidence, profile, report, pages)
        log["self_check"]["must_failed_final"] = problems
        if problems:
            stamps.append(in_plain_words(problems))
        save_report(work_dir, report, stamps, facts_as_of)
        finish(report, stamps, facts_as_of)
    except (StageError, BillingGuardError) as error:
        log["error"] = str(error)
    except BaseException as error:  # a bug or Ctrl-C: log it, then show it
        log["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        # On the subscription the API price is only a yardstick; no key is billed.
        log["api_price_usd"] = round(
            sum(s["usage"]["api_price_usd"] for s in log["stages"].values() if s["usage"]), 4
        )
        log["billed_usd"] = log["api_price_usd"] if billing == "api" else 0.0
        log["billed_total_usd"] = round(log["billed_before_usd"] + log["billed_usd"], 4)
        log["finished"] = now()
        log["minutes_total"] = round(minutes_before + minutes_between(log), 1)
        log_file.write_text(json.dumps(log, indent=2), encoding="utf-8")
    return log


def main():
    parser = argparse.ArgumentParser(description="First Look")
    parser.add_argument("deck", help="path to the pitch deck PDF")
    parser.add_argument("--from-stage", type=int, choices=(1, 2, 3, 5), default=1,
                        help="2 = reuse saved facts, 3 = reuse saved research too, 5 = only check the fit again")
    parser.add_argument("--model", choices=config.MODELS, help="override the model for every stage")
    parser.add_argument("--billing", choices=BILLING_MODES, default=settings.billing())
    args = parser.parse_args()
    if args.billing == "subscription" and not settings.allow_plan():
        print("This copy works with an API key only. Use --billing api.")
        return 1

    # One run at a time, however it was started, so two can't drain the plan at once.
    config.WORK.mkdir(exist_ok=True)
    lock = (config.WORK / ".lock").open("w")  # released when this program ends
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("Another deck is running. Try again when it finishes.")
        return 1

    log = run(args.deck, args.model, args.billing, args.from_stage)

    print(f"\nEnding: {log['ending']}" + (f" ({log['error']})" if log["error"] else ""))
    for name, stage in log["stages"].items():
        if usage := stage["usage"]:
            print(f"{name}: {usage['replies']} replies, {usage['input_tokens']:,} tokens in, "
                  f"{usage['output_tokens']:,} out, {stage.get('searches', 0)} searches")
    for group, counts in log.get("statuses", {}).items():
        print(f"{group}: " + ", ".join(f"{n} {status}" for status, n in counts.items()))
    if "verdict" in log:
        print(f"{log['verdict']} | " + ", ".join(f"{t} {n}" for t, n in log["scores"].items()))
    label = "Billed to API key" if args.billing == "api" else "Equivalent API cost (not billed)"
    print(f"{label}: ${log['api_price_usd']:.4f}")
    for path in log["outputs"]:
        print(f"File: {path}")
    return 1 if log["ending"] == "stopped" else 0


if __name__ == "__main__":
    sys.exit(main())
