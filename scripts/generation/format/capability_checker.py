"""Inspect configured generation capabilities and derive which asset subtypes can be produced.

Detection is local and read-only: binaries on PATH, files (or glob patterns), importable Python modules and whether
environment variables are set (never their values). No provider is called, so a hosted provider
with credentials is only `configured_unverified`; nothing here proves quota, cost or render quality.
"""

from __future__ import annotations

import glob
import importlib.util
import os
import shutil
from pathlib import Path

from scripts.utils.run_paths import SKILL_ROOT

# Best to worst. A route is as good as its weakest capability.
ROUTE_STATUS = ("available", "unverified", "unavailable")


def _holds(req: dict, env, root: Path) -> tuple[bool, str]:
    if "any_of" in req:
        results = [_holds(r, env, root) for r in req["any_of"]]
        hit = next((d for ok, d in results if ok), None)
        return (True, hit) if hit else (False, "none of: " + ", ".join(d for _, d in results))
    kind, value = next(iter(req.items()))
    if kind == "binary":
        return bool(shutil.which(value)), f"binary {value}"
    if kind == "glob":                       # e.g. an installed plugin whose version folder varies
        return bool(glob.glob(os.path.expanduser(value))), f"glob {value}"
    if kind == "path":
        p = Path(value) if Path(value).is_absolute() else root / value
        return p.exists(), f"path {value}"
    if kind == "python_module":
        return importlib.util.find_spec(value) is not None, f"python module {value}"
    return bool(env.get(value)), f"env {value}"


def inspect_capabilities(fcfg: dict, *, env=None, root: Path = SKILL_ROOT) -> list[dict]:
    env = os.environ if env is None else env
    allow_paid = fcfg["production_policy"]["allow_paid_providers"]
    out = []
    for c in fcfg["generation_capabilities"]:
        checks = [_holds(r, env, root) for r in c["requires"]]
        detected = [d for ok, d in checks if ok]
        missing = [d for ok, d in checks if not ok]
        if not c["enabled"]:
            status = "disabled"
        elif c["cost_class"] == "paid" and not allow_paid:
            status = "blocked_by_policy"
        elif not checks:
            status = "unknown"
        elif missing:
            status = "not_configured"
        else:
            status = "configured_unverified" if c["kind"] == "hosted_api" else "available"
        out.append({"capability_id": c["id"], "kind": c["kind"], "method": c["method"],
                    "cost_class": c["cost_class"], "status": status, "detected": detected, "missing": missing,
                    "licensing": c.get("licensing"), "note": c.get("note"),
                    "quota": "unknown" if c["kind"] == "hosted_api" else "not_applicable"})
    return out


def route_status(route: list[str], statuses: dict[str, str]) -> str:
    worst = "available"
    for cid in route:
        s = statuses.get(cid)
        step = "available" if s == "available" else "unverified" if s == "configured_unverified" else "unavailable"
        worst = max(worst, step, key=ROUTE_STATUS.index)
    return worst


def feasibility(fcfg: dict, capabilities: list[dict]) -> dict:
    """Per format and subtype: which configured routes are usable now."""
    statuses = {c["capability_id"]: c["status"] for c in capabilities}
    formats = {}
    for f in fcfg["formats"]:
        subs = {}
        for sid in f["asset_subtypes"]:
            routes = [{"route": r, "status": route_status(r, statuses)}
                      for r in fcfg["asset_subtypes"][sid]["production_routes"]]
            best = min((r["status"] for r in routes), key=ROUTE_STATUS.index)
            subs[sid] = {"status": best, "routes": routes}
        best = min((s["status"] for s in subs.values()), key=ROUTE_STATUS.index) if subs else "unavailable"
        formats[f["id"]] = {"enabled": f["enabled"], "status": best if f["enabled"] else "unavailable",
                            "subtypes": subs}
    return formats


def assessment(fcfg: dict, *, env=None, root: Path = SKILL_ROOT) -> dict:
    caps = inspect_capabilities(fcfg, env=env, root=root)
    return {"capabilities": caps, "formats": feasibility(fcfg, caps),
            "policy": fcfg["production_policy"],
            "limitations": ["Detection only: tools were found, not test-rendered; hosted providers were not called, "
                            "so their availability, quota and cost are unknown",
                            "Production quality and render time are judged in Step 08, not here"]}
