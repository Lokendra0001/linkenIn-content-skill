"""Patch the live "LinkedIn Publisher Automation" workflow on n8n so "Pick next post" reads the post text from
Post Description for every type (the Content tab no longer has a Post Caption column).

Reads N8N_API_KEY (and optional N8N_BASE_URL) from the skill's .env; never prints them. Fetches the live workflow,
changes only that node's code, and saves it back: credentials, other nodes and the active state are untouched.

    .venv/bin/python n8n/update_pick_node.py            # show what would change
    .venv/bin/python n8n/update_pick_node.py --apply    # save it
"""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_ID = "mkj234pONy0CsT3L"
NODE = "Pick next post"
OLD = "const text = kind === 'text' ? str(r['Post Description']) : str(r['Post Caption']);"
NEW = "const text = str(r['Post Description']);  // the full post text for every type"
KEEP = ("name", "nodes", "connections", "settings", "staticData")    # fields the public API accepts on update


def env() -> dict:
    out = {}
    for line in (ROOT / ".env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def call(method: str, url: str, key: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"X-N8N-API-KEY": key, "Content-Type": "application/json",
                                          "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def main(argv: list[str]) -> int:
    e = env()
    key = e.get("N8N_API_KEY")
    if not key:
        print("N8N_API_KEY is missing from .env (n8n: Settings > n8n API > Create an API key)")
        return 2
    base = (e.get("N8N_BASE_URL") or "https://n8nn.copyflowtrading.tech").rstrip("/")
    url = f"{base}/api/v1/workflows/{WORKFLOW_ID}"
    wf = call("GET", url, key)
    node = next((n for n in wf["nodes"] if n["name"] == NODE), None)
    code = (node or {}).get("parameters", {}).get("jsCode", "")
    if NEW in code:
        print(f"{wf['name']}: already reads Post Description for every type; nothing to do")
        return 0
    if OLD not in code:
        print(f"{wf['name']}: '{NODE}' does not contain the expected caption line; not changed")
        return 1
    node["parameters"]["jsCode"] = code.replace(OLD, NEW)
    print(f"{wf['name']} ({'active' if wf.get('active') else 'inactive'}): '{NODE}'\n  - {OLD}\n  + {NEW}")
    if "--apply" not in argv:
        print("dry run; rerun with --apply to save")
        return 0
    body = {k: wf[k] for k in KEEP if k in wf}
    body["settings"] = {k: v for k, v in (wf.get("settings") or {}).items()
                        if k in ("executionOrder", "timezone", "saveDataErrorExecution", "saveDataSuccessExecution",
                                 "saveManualExecutions", "saveExecutionProgress", "executionTimeout",
                                 "errorWorkflow", "callerPolicy")}
    saved = call("PUT", url, key, body)
    ok = NEW in next(n for n in saved["nodes"] if n["name"] == NODE)["parameters"]["jsCode"]
    print("saved and verified" if ok else "saved, but the node does not show the change; check n8n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
