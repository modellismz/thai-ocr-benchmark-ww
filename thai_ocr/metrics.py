"""Pool raw counts across all input pages, including failed reads."""
from collections import Counter
from . import scoring

GEMINI = "Gemini 3.5 Flash-Lite"
NAMES = {"registered": "Registered", "optimized": "Optimized", "flash-lite": GEMINI,
         "optimized-qwen4": "Typhoon + Qwen4 35B A3B (Optimized)", "typhoon": "Typhoon"}


def accuracy(name, pairs):
    totals = Counter()
    for key, output in pairs:
        ref = scoring.key_forms(key)[0]
        if not ref:
            raise ValueError("Empty reference")
        totals.update(scoring.score_page(key, output))
        totals.update(pages=1, success=int(bool(output.strip())), ordered_length=len(ref),
                      ordered_edits=scoring.edits(ref, scoring.canonical(output)))
    if not totals["reference_characters"]:
        raise ValueError("No scoreable references")
    return dict(name=name, pages=totals["pages"], success=totals["success"],
                characters=totals["reference_characters"], edits=totals["edits"],
                cer=totals["edits"] / totals["reference_characters"],
                ordered_cer=totals["ordered_edits"] / totals["ordered_length"],
                ordered_edits=totals["ordered_edits"], ordered_length=totals["ordered_length"],
                numbers=totals["critical"], missed=totals["critical"] - totals["critical_found"])


def reliability(name, records, seconds):
    failed = sorted(r["page"] for r in records if not r["ok"])
    attempts = [a for r in records for a in r["attempts"]]
    costs = [a.get("cost_usd") for a in attempts]
    return dict(name=name, pages=len(records), first=sum(r["ok"] and len(r["attempts"]) == 1
                                                       for r in records),
                success=len(records) - len(failed), calls=len(attempts), seconds=seconds,
                failed_ids=failed, cost_usd=round(sum(costs), 9) if costs and None not in costs else None)
