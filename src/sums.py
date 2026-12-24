"""Redo the deck's own arithmetic. Plain code, no Claude.

Claude only copies out the numbers. Whether they add up is decided here, and the
working is shown, so anyone can check it by hand.
"""

import itertools
import math
import re

# How far off a figure must be before we call it wrong. Smaller gaps are rounding.
ROUNDING = 0.05
BOUND_SLACK = 0.03


def plain(value):
    """2450000 -> 2,450,000 and 7.4286 -> 7.4."""
    return f"{value:,.0f}" if abs(value - round(value)) < 1e-9 or abs(value) >= 1000 else f"{value:,.1f}"


def rounding_step(stated):
    """Half of the last digit written: 12 may stand for anything from 11.5 to 12.5."""
    text = f"{stated:.10f}".rstrip("0").rstrip(".")
    return 0.5 * 10 ** -len(text.split(".")[1]) if "." in text else 0.5


def span(figure):
    """The values a written figure can stand for: "$4 Bn" may be anything from 3.5 to 4.5 Bn."""
    written = re.search(r"\d[\d,]*(?:\.\d+)?", figure.get("as_written", ""))
    number = float(written.group().replace(",", "")) if written else 0
    if not number:
        return (figure["value"],)
    decimals = len(written.group().partition(".")[2])
    share = 0.5 * 10 ** -decimals / number
    return (figure["value"] * (1 - share), figure["value"] * (1 + share))


def compute(kind, values, years):
    """(result, working), or None if the inputs can't be used."""
    if not all(math.isfinite(v) for v in values):
        return None
    if kind == "total":
        if len(values) < 2:
            return None
        return sum(values), f"{' + '.join(map(plain, values))} = {plain(sum(values))}"
    if len(values) != 2:
        return None
    first, second = values
    if kind == "share_percent":
        if second <= 0:
            return None
        result = first / second * 100
        return result, f"{plain(first)} ÷ {plain(second)} = {plain(result)}%"
    if first <= 0 or second <= 0:
        return None
    if kind == "multiple":
        return second / first, f"{plain(second)} ÷ {plain(first)} = {plain(second / first)}x"
    if kind == "percent_change":
        result = (second - first) / first * 100
        return result, f"({plain(second)} − {plain(first)}) ÷ {plain(first)} = {plain(result)}%"
    if kind == "cagr_percent" and years and years > 0:
        result = ((second / first) ** (1 / years) - 1) * 100
        return result, f"({plain(second)} ÷ {plain(first)}) ^ (1 ÷ {plain(years)}) − 1 = {plain(result)}% a year"
    return None


def clearly_off(kind, stated, bound, result):
    if bound == "at_least":
        return result < stated - max(abs(stated) * BOUND_SLACK, rounding_step(stated))
    if bound == "at_most":
        return result > stated + max(abs(stated) * BOUND_SLACK, rounding_step(stated))
    allowed = max(abs(stated) * ROUNDING, rounding_step(stated))
    if kind.endswith("percent") or kind == "percent_change":
        allowed = max(allowed, 1.0)  # a point either way
    return abs(result - stated) > allowed


def check(entry):
    """The working if the claim's own numbers contradict it, else None."""
    inputs = entry.get("inputs") or []
    if not inputs or not all(re.search(r"\d", i.get("as_written", "")) for i in inputs):
        return None
    # A part and its whole from different slides are too easily measuring different things.
    if entry["kind"] == "share_percent" and len({i["page"] for i in inputs}) > 1:
        return None
    done = compute(entry["kind"], [i["value"] for i in inputs], entry.get("years"))
    if done is None:
        return None
    # Wrong only if no reading of the rounded inputs gets close. The results form one
    # range, so test the point in it that is nearest to what the deck says.
    results = []
    for values in itertools.product(*(span(i) for i in inputs)):
        other = compute(entry["kind"], list(values), entry.get("years"))
        if other is None:
            return None
        results.append(other[0])
    lowest, highest = min(results), max(results)
    if entry["kind"] == "total" and any("+" in i["as_written"] for i in inputs):
        highest = math.inf  # "₹80 Mn+" means at least that much
    nearest = min(max(entry["stated"], lowest), highest)
    if not clearly_off(entry["kind"], entry["stated"], entry["bound"], nearest):
        return None
    unit = {"multiple": "x", "total": ""}.get(entry["kind"], "%")
    words = {"at_least": "at least ", "at_most": "at most ", "exact": ""}[entry["bound"]]
    pages = "".join(f"[D{n}]" for n in sorted({i["page"] for i in inputs}))
    read = "; ".join(f"{i['label']}: {i['as_written']}" for i in inputs)
    return (f"The deck's own numbers don't match. It says {words}{plain(entry['stated'])}{unit}, "
            f"but {done[1]} (from {read}) {pages}.")


def apply_sums(facts, evidence):
    """The evidence, with claims marked Contradicted where the deck's own numbers disagree."""
    wrong = {}
    for entry in facts.get("sums") or []:
        if working := check(entry):
            wrong.setdefault(entry["claim_id"], working)
    items = [{**item, "status": "Contradicted", "finding": wrong[item["id"]], "counter_evidence": "",
              "reached": True, "arithmetic": True} if item["id"] in wrong else item
             for item in evidence["items"]]
    return {**evidence, "items": items}
