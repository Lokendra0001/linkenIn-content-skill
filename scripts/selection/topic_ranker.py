"""Deterministic ranking of evaluated topics and the ranking-override rule.

Ties are broken in this order:
1. total score, highest first;
2. each criterion score in turn, most heavily weighted first (the max_score order in
   config/scoring-rules.yaml; equal weights keep their configured order);
3. Step 03 verification confidence (high, medium, low);
4. event_id.

Nothing here is random. The rank orders candidates; it does not select them. Claude chooses
the combination, and any selection that passes over a higher-ranked selectable topic must say why.
"""

from __future__ import annotations

CONFIDENCE_ORDER = {"high": 0, "medium": 1, "low": 2}


def tie_break_order(criteria: list[dict]) -> list[str]:
    indexed = sorted(enumerate(criteria), key=lambda ic: (-ic[1]["max_score"], ic[0]))
    return [c["id"] for _, c in indexed]


def tie_break_rule(criteria: list[dict]) -> str:
    return ("total_score desc, then " + ", ".join(f"{cid} desc" for cid in tie_break_order(criteria))
            + ", then verification_confidence (high > medium > low), then event_id asc")


def rank(topics: list[dict], criteria: list[dict]) -> list[dict]:
    """Sort scored topics and set `rank` (1 = best). Returns the sorted list."""
    order = tie_break_order(criteria)
    ranked = sorted(topics, key=lambda t: (-t["total_score"],
                                           *(-t["scoring_breakdown"][cid]["score"] for cid in order),
                                           CONFIDENCE_ORDER.get(t["verification_confidence"], 9), t["event_id"]))
    for i, t in enumerate(ranked, 1):
        t["rank"] = i
    return ranked


def passed_over(ranked: list[dict], minimum_score: int) -> dict[str, list[str]]:
    """For each selected topic, the higher-ranked reserve topics that also met the minimum score.
    A non-empty list means the selection overrides the numerical ranking."""
    out = {}
    for t in ranked:
        if t["selection_status"] != "selected":
            continue
        out[t["event_id"]] = [o["event_id"] for o in ranked if o["rank"] < t["rank"]
                              and o["selection_status"] == "reserve" and o["total_score"] >= minimum_score]
    return out
