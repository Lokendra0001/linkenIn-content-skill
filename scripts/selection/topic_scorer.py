"""Score validation and arithmetic for Step 04.

Claude assigns every criterion score and its justification. This module only checks them
against config/scoring-rules.yaml, sums them and maps the total to its configured band.
"""

from __future__ import annotations

MIN_JUSTIFICATION_CHARS = 20


def score_errors(scores: dict, criteria: list[dict]) -> tuple[list[str], list[str]]:
    """(range errors, justification errors) for one topic's {criterion_id: {score, justification}}."""
    ranges, reasons = [], []
    configured = {c["id"]: c["max_score"] for c in criteria}
    for cid in configured:
        if cid not in scores:
            ranges.append(f"missing score for {cid}")
    for cid, entry in scores.items():
        if cid not in configured:
            ranges.append(f"{cid} is not a configured criterion")
            continue
        value = entry.get("score")
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= configured[cid]:
            ranges.append(f"{cid} score {value!r} is outside 0..{configured[cid]}")
        if len((entry.get("justification") or "").strip()) < MIN_JUSTIFICATION_CHARS:
            reasons.append(f"{cid} needs a justification of at least {MIN_JUSTIFICATION_CHARS} characters")
    return ranges, reasons


def total_score(scores: dict, criteria: list[dict]) -> int:
    return sum(scores[c["id"]]["score"] for c in criteria)


def score_band(total: int, thresholds: list[dict]) -> str:
    for band in thresholds:
        if band["min"] <= total <= band["max"]:
            return band["band"]
    raise ValueError(f"total {total} is outside every configured threshold band")


def reject_ceiling(thresholds: list[dict]) -> int:
    """Highest total that still falls in the 'reject' band."""
    return next(b["max"] for b in thresholds if b["band"] == "reject")


def breakdown(scores: dict, criteria: list[dict]) -> tuple[dict, dict]:
    """({criterion: {score, max_score}}, {criterion: justification}) in configured order."""
    return ({c["id"]: {"score": scores[c["id"]]["score"], "max_score": c["max_score"]} for c in criteria},
            {c["id"]: scores[c["id"]]["justification"].strip() for c in criteria})
