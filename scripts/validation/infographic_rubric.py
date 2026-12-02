"""The infographic review rubric (config/quality-assurance.yaml `infographic_review`), applied to an actual image.

Claude opens the image and gives, per criterion, an integer score on the scale, an answer (true/false) for every
reject flag, and notes. Code checks that the review is complete, weights it to a score out of 100, and decides:
an image passes only at `min_score` or above with no flag raised. Step 08 uses it to choose among candidates and
Step 09 to approve the final image.
"""

from __future__ import annotations

from pathlib import Path

from scripts.research.config_loader import DEFAULT_CONFIG_DIR, load_yaml


class RubricError(ValueError):
    pass


def load(config_dir: Path = DEFAULT_CONFIG_DIR) -> dict:
    r = (load_yaml(config_dir / "quality-assurance.yaml") or {}).get("infographic_review") or {}
    if sum((r.get("criteria") or {}).values()) != 100:
        raise RubricError("quality-assurance.yaml: infographic_review.criteria weights must total 100")
    if not r.get("reject_if") or not 0 < int(r.get("min_score", 0)) <= 100 or int(r.get("scale", 0)) < 1:
        raise RubricError("quality-assurance.yaml: infographic_review needs reject_if, min_score 1-100 and a scale")
    return r


def problems(entry: dict, rubric: dict) -> list[str]:
    """What is missing or malformed in one review (empty when it is complete)."""
    top, out = int(rubric["scale"]), []
    sc, fl = entry.get("scores") or {}, entry.get("reject_flags") or {}
    bad = [k for k in rubric["criteria"] if not isinstance(sc.get(k), int) or isinstance(sc.get(k), bool)
           or not 0 <= sc[k] <= top]
    if bad:
        out.append(f"needs an integer 0-{top} for {bad}")
    extra = sorted(set(sc) - set(rubric["criteria"]))
    if extra:
        out.append(f"unknown criteria {extra}")
    unanswered = [k for k in rubric["reject_if"] if not isinstance(fl.get(k), bool)]
    if unanswered:
        out.append(f"answer every reject flag with true or false: {unanswered}")
    unknown = sorted(set(fl) - set(rubric["reject_if"]))
    if unknown:
        out.append(f"unknown reject flags {unknown}")
    if len((entry.get("notes") or "").strip()) < 10:
        out.append("needs notes naming what was checked and any problem found")
    return out


def evaluate(entry: dict, rubric: dict) -> dict:
    """Weighted score out of 100, the raised flags and the verdict for a complete review."""
    top, sc = int(rubric["scale"]), entry["scores"]
    rows = {k: {"score": sc[k], "weight": w, "points": round(w * sc[k] / top, 2)} for k, w in rubric["criteria"].items()}
    total = round(sum(r["points"] for r in rows.values()), 1)
    flags = [k for k in rubric["reject_if"] if entry["reject_flags"][k]]
    reasons = [f"rejected: {k}" for k in flags]
    if total < rubric["min_score"]:
        reasons.append(f"score {total} is below {rubric['min_score']}")
    return {"criteria": rows, "total": total, "min_score": rubric["min_score"], "reject_flags": flags,
            "passed": not reasons, "reasons": reasons, "notes": entry.get("notes")}
