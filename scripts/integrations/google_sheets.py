"""Google Sheets provider for persistent operational state (Sheets API v4 over HTTPS).

- Authentication: a Google service account whose JSON key path is in
  GOOGLE_APPLICATION_CREDENTIALS and which has edit access to the spreadsheet in
  GOOGLE_SHEETS_SPREADSHEET_ID. Neither value is logged; the access token is held in memory.
- Requests: one `values:batchGet` per read and one `values:batchUpdate` per write (never a
  request per cell). Values are written RAW, so text that starts with "=" is never a formula.
- Failures: 429, 5xx and timeouts are retried a bounded number of times with exponential
  backoff (Retry-After honoured). 401 refreshes the token once. 403/404 and exhausted retries
  raise StorageUnavailable. There is no fallback to local files.

The publishing queue rows are written by Step 10 Final Export (future); this module only provides the
storage operations. The skill never publishes to LinkedIn.
"""

from __future__ import annotations

import os
import random
import time
from typing import Callable
from urllib.parse import quote

import httpx

from scripts.persistence.store import StorageUnavailable, Store

API = "https://sheets.googleapis.com/v4/spreadsheets"
SCOPES = ("https://www.googleapis.com/auth/spreadsheets",)
RETRY_STATUS = {429, 500, 502, 503, 504}
LAST_COLUMN = "ZZ"


def service_account_token(credentials_path: str) -> Callable[[bool], str]:
    """Token provider from a service-account key. Requires google-auth (and requests)."""
    try:
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account
    except ImportError:
        raise StorageUnavailable("google-auth is not installed: pip install google-auth requests")
    try:
        creds = service_account.Credentials.from_service_account_file(credentials_path, scopes=list(SCOPES))
    except (OSError, ValueError) as e:
        raise StorageUnavailable(f"service-account credentials could not be loaded ({type(e).__name__})")

    def token(refresh: bool = False) -> str:
        if refresh or not creds.valid:
            try:
                creds.refresh(Request())
            except Exception as e:  # noqa: BLE001 — google-auth raises several transport types
                raise StorageUnavailable(f"Google authentication failed ({type(e).__name__})")
        return creds.token
    return token


def _range(title: str, cell: str = "") -> str:
    escaped = title.replace("'", "''")
    return f"'{escaped}'!{cell}" if cell else f"'{escaped}'"


class GoogleSheetsStore(Store):
    provider = "google_sheets"

    def __init__(self, cfg: dict, spreadsheet_id: str, token: Callable[[bool], str], *,
                 timeout: float, transport: httpx.BaseTransport | None = None, sleep=time.sleep):
        super().__init__(cfg)
        gs = cfg["google_sheets"]
        self.spreadsheet_id = spreadsheet_id
        self._token = token
        self.max_attempts = gs["max_attempts"]
        self.backoff_base = float(gs.get("backoff_base_seconds") or 1.0)
        self.backoff_max = float(gs.get("backoff_max_seconds") or 30)
        self.sleep = sleep
        self.client = httpx.Client(base_url=f"{API}/{quote(spreadsheet_id, safe='')}", timeout=timeout,
                                   transport=transport)
        self.requests = 0
        self._titles: list[str] | None = None
        self._grid: dict[str, dict] = {}        # title -> {sheetId, rowCount, columnCount}

    @classmethod
    def from_env(cls, cfg: dict, *, env=os.environ, token=None, transport=None, sleep=time.sleep):
        gs = cfg["google_sheets"]
        spreadsheet_id = (env.get(gs["spreadsheet_id_env"]) or env.get("GOOGLE_SPREADSHEET_ID") or "").strip()  # alias
        creds = (env.get(gs["credentials_env"]) or "").strip()
        missing = [n for n, v in ((gs["spreadsheet_id_env"], spreadsheet_id),
                                  (gs["credentials_env"], creds or token)) if not v]
        if missing:
            raise StorageUnavailable(f"Google Sheets is not configured: set {', '.join(missing)}")
        raw_timeout = env.get(gs["timeout_env"]) or gs["default_timeout_seconds"]
        try:
            timeout = float(raw_timeout)
        except ValueError:
            raise StorageUnavailable(f"{gs['timeout_env']} must be a number of seconds")
        if token is None:
            if creds and not os.path.isabs(creds):   # relative paths in .env are relative to the skill root
                from scripts.utils.run_paths import SKILL_ROOT
                creds = str(SKILL_ROOT / creds)
            if not os.path.isfile(creds):
                raise StorageUnavailable(f"{gs['credentials_env']} does not point to a readable file")
            token = service_account_token(creds)
        return cls(cfg, spreadsheet_id, token, timeout=timeout, transport=transport, sleep=sleep)

    # ------------------------------------------------------------------ HTTP
    def _request(self, method: str, path: str, *, retry_safe: bool = True, **kw) -> dict:
        refreshed = False
        attempt = 0
        while True:
            attempt += 1
            headers = {"Authorization": f"Bearer {self._token(refreshed)}"}
            self.requests += 1
            try:
                r = self.client.request(method, path, headers=headers, **kw)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                if not retry_safe:
                    raise StorageUnavailable(f"Google Sheets write outcome is uncertain ({type(e).__name__}); "
                                             "inspect the spreadsheet before retrying")
                if attempt >= self.max_attempts:
                    raise StorageUnavailable(f"Google Sheets unreachable after {attempt} attempts "
                                             f"({type(e).__name__})")
                self.sleep(self._delay(attempt, None))
                continue
            if r.status_code == 401 and not refreshed:
                refreshed = True
                attempt -= 1               # the refresh is not a retry of a transient failure
                continue
            if r.status_code in RETRY_STATUS:
                if not retry_safe and r.status_code >= 500:
                    raise StorageUnavailable(f"Google Sheets write outcome is uncertain ({r.status_code}); "
                                             "inspect the spreadsheet before retrying")
                if attempt >= self.max_attempts:
                    raise StorageUnavailable(f"Google Sheets returned {r.status_code} after {attempt} attempts "
                                             "(rate limit or service error)")
                self.sleep(self._delay(attempt, r.headers.get("retry-after")))
                continue
            if r.status_code in (401, 403):
                raise StorageUnavailable(f"Google Sheets denied access ({r.status_code}): share the spreadsheet "
                                         "with the service account as an editor")
            if r.status_code == 404:
                raise StorageUnavailable("spreadsheet not found: check GOOGLE_SHEETS_SPREADSHEET_ID")
            if r.status_code >= 400:
                message = ""
                try:
                    message = (r.json().get("error") or {}).get("message", "")[:200]
                except ValueError:
                    pass
                raise StorageUnavailable(f"Google Sheets request failed ({r.status_code}) {message}".strip())
            return r.json() if r.content else {}

    def _delay(self, attempt: int, retry_after: str | None) -> float:
        if retry_after:
            try:
                return min(self.backoff_max, float(retry_after))
            except ValueError:
                pass
        return min(self.backoff_max, self.backoff_base * 2 ** (attempt - 1)) * (0.8 + 0.4 * random.random())

    # ------------------------------------------------------------------ provider primitives
    def check(self) -> dict:
        endpoint = f"{API}/{quote(self.spreadsheet_id, safe='')}"
        meta = self._request("GET", endpoint, params={"fields": "properties.title,sheets.properties(title,sheetId,"
                                                          "gridProperties(rowCount,columnCount))"})
        title = (meta.get("properties") or {}).get("title")
        expected = self.cfg["google_sheets"]["spreadsheet_name"]
        if title != expected:
            raise StorageUnavailable(f"spreadsheet title is {title!r}, expected {expected!r}: refusing to write "
                                     "to a spreadsheet that may not be this project's")
        self._titles = [s["properties"]["title"] for s in meta.get("sheets") or []]
        self._grid = {s["properties"]["title"]: {"sheetId": s["properties"].get("sheetId"),
                                                 **(s["properties"].get("gridProperties") or {})}
                      for s in meta.get("sheets") or []}
        return {"provider": self.provider, "spreadsheet_title": title, "worksheets": self._titles}

    def _existing_titles(self) -> list[str]:
        if self._titles is None:
            self.check()
        return list(self._titles)

    def _create_worksheets(self, titles: list[str]) -> None:
        cols = {s.title: len(s.columns) for s in self.sheets.values()}
        endpoint = f"{API}/{quote(self.spreadsheet_id, safe='')}:batchUpdate"
        self._request("POST", endpoint, retry_safe=False, json={"requests": [
            {"addSheet": {"properties": {"title": t, "gridProperties": {"rowCount": 1000, "columnCount": cols[t],
                                                                         "frozenRowCount": 1}}}}
            for t in titles]})
        self._titles = None
        self.check()                         # learn the new sheet ids and grid sizes

    def _ensure_grid(self, title: str, rows: int, cols: int) -> None:
        """Append rows/columns when a write would exceed the worksheet grid (one request)."""
        g = self._grid.get(title) or {}
        requests = []
        if g.get("sheetId") is None:
            return
        if cols > int(g.get("columnCount") or 26):
            requests.append({"appendDimension": {"sheetId": g["sheetId"], "dimension": "COLUMNS",
                                                 "length": cols - int(g.get("columnCount") or 26)}})
        if rows > int(g.get("rowCount") or 1000):
            requests.append({"appendDimension": {"sheetId": g["sheetId"], "dimension": "ROWS",
                                                 "length": max(500, rows - int(g.get("rowCount") or 1000))}})
        if requests:
            endpoint = f"{API}/{quote(self.spreadsheet_id, safe='')}:batchUpdate"
            self._request("POST", endpoint, retry_safe=False, json={"requests": requests})
            self._titles = None
            self.check()

    LONG_TEXT = ("post_content", "event_summary", "content_opportunity", "status_reason", "archive_reason",
                 "media_manifest", "alt_text", "warnings", "errors", "export_errors", "score_breakdown",
                 "status_history", "content_summary", "error_message")
    TITLES = ("normalized_title", "post_title", "topic_title")

    def _column_width(self, name: str) -> int:
        if name in self.LONG_TEXT:
            return 320
        if name in self.TITLES:
            return 300
        if name.endswith(("_url", "_urls")) or name in ("media_public_ids", "queue_reference", "evidence_reference"):
            return 260
        if name.endswith("_id") or name in ("event_fingerprint", "run_reference"):
            return 170
        return 140

    def _apply_layout(self, titles: list[str]) -> list[str]:
        """One line per row (long text is clipped; the full value shows in the cell and the formula bar), a bold
        shaded header, the header row and first column frozen, and column widths by kind. Formatting only:
        no value is changed."""
        self._titles = None
        self.check()
        headers = self._read_raw(titles)
        requests = []
        for title in titles:
            g = self._grid.get(title) or {}
            sid = g.get("sheetId")
            if sid is None:
                continue
            header = [str(h) for h in (headers.get(title) or [[]])[0]]
            rows = int(g.get("rowCount") or 1000)
            requests += [
                {"updateSheetProperties": {"properties": {"sheetId": sid, "gridProperties": {
                    "frozenRowCount": 1, "frozenColumnCount": 1}},
                    "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount"}},
                {"repeatCell": {"range": {"sheetId": sid, "startRowIndex": 1, "endRowIndex": rows},
                                "cell": {"userEnteredFormat": {"wrapStrategy": "CLIP", "verticalAlignment": "MIDDLE"}},
                                "fields": "userEnteredFormat.wrapStrategy,userEnteredFormat.verticalAlignment"}},
                {"repeatCell": {"range": {"sheetId": sid, "startRowIndex": 0, "endRowIndex": 1},
                                "cell": {"userEnteredFormat": {
                                    "wrapStrategy": "CLIP", "verticalAlignment": "MIDDLE",
                                    "backgroundColor": {"red": 0.91, "green": 0.93, "blue": 0.96},
                                    "textFormat": {"bold": True}}},
                                "fields": "userEnteredFormat(wrapStrategy,verticalAlignment,backgroundColor,textFormat.bold)"}},
                {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "ROWS", "startIndex": 0,
                                                         "endIndex": 1},
                                               "properties": {"pixelSize": 32}, "fields": "pixelSize"}},
                {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "ROWS", "startIndex": 1,
                                                         "endIndex": rows},
                                               "properties": {"pixelSize": 24}, "fields": "pixelSize"}}]
            requests += [{"updateDimensionProperties": {
                "range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
                "properties": {"pixelSize": self._column_width(name)}, "fields": "pixelSize"}}
                for i, name in enumerate(header)]
        if requests:
            endpoint = f"{API}/{quote(self.spreadsheet_id, safe='')}:batchUpdate"
            self._request("POST", endpoint, json={"requests": requests})
        return titles

    def _read_raw(self, titles: list[str]) -> dict[str, list[list]]:
        existing = set(self._existing_titles())
        present = [t for t in titles if t in existing]
        out = {t: None for t in titles if t not in existing}
        if present:
            data = self._request("GET", "/values:batchGet",
                                 params=[("ranges", _range(t, f"A:{LAST_COLUMN}")) for t in present]
                                 + [("valueRenderOption", "UNFORMATTED_VALUE"), ("majorDimension", "ROWS")])
            ranges = data.get("valueRanges") or []
            if len(ranges) != len(present):
                raise StorageUnavailable("Google Sheets returned an incomplete batch read")
            for t, vr in zip(present, ranges):
                out[t] = vr.get("values") or []
        return out

    def _write_raw(self, title: str, header: list[str] | None, rows: dict[int, list]) -> None:
        data = []
        if header is not None:
            data.append({"range": _range(title, "A1"), "values": [header]})
        data += [{"range": _range(title, f"A{i + 2}"), "values": [cells]} for i, cells in sorted(rows.items())]
        if data:
            width = max(len(d["values"][0]) for d in data)
            self._ensure_grid(title, max(rows, default=-1) + 2, width)
            self._request("POST", "/values:batchUpdate", json={"valueInputOption": "RAW", "data": data})


class GoogleTable:
    """Range-level access to one free-form tab (the Content tab), reusing the store's authenticated client.

    Values are written RAW (never formulas). Only the ranges given are written, so columns owned by people or
    n8n are never touched."""

    def __init__(self, gs: GoogleSheetsStore):
        self.gs = gs

    def _batch(self, requests: list[dict], *, retry_safe: bool) -> None:
        endpoint = f"{API}/{quote(self.gs.spreadsheet_id, safe='')}:batchUpdate"
        self.gs._request("POST", endpoint, retry_safe=retry_safe, json={"requests": requests})

    def _sheet_id(self, title: str):
        self.gs._titles = None
        self.gs.check()
        return (self.gs._grid.get(title) or {}).get("sheetId")

    def read(self, title: str) -> list[list] | None:
        return self.gs._read_raw([title])[title]

    def create(self, title: str, header: list[str]) -> None:
        self._batch([{"addSheet": {"properties": {"title": title, "index": 0, "gridProperties": {
            "rowCount": 1000, "columnCount": len(header), "frozenRowCount": 1}}}}], retry_safe=False)
        self.gs._titles = None
        self.gs.check()
        self.write(title, [("A1", [header])])

    def write(self, title: str, ranges: list[tuple[str, list[list]]]) -> None:
        if not ranges:
            return
        last = max(int("".join(ch for ch in a1.split(":")[-1] if ch.isdigit()) or 1) for a1, _ in ranges)
        width = max(len(v[0]) for _, v in ranges)
        self.gs._ensure_grid(title, last, width)
        self.gs._request("POST", "/values:batchUpdate", json={
            "valueInputOption": "RAW", "data": [{"range": _range(title, a1), "values": v} for a1, v in ranges]})

    def delete_rows(self, title: str, row_numbers: list[int]) -> None:
        sid = self._sheet_id(title)
        if sid is None or not row_numbers:
            return
        self._batch([{"deleteDimension": {"range": {"sheetId": sid, "dimension": "ROWS", "startIndex": n - 1,
                                                    "endIndex": n}}}
                     for n in sorted(set(row_numbers), reverse=True)], retry_safe=False)

    def insert_columns(self, title: str, before: int, count: int) -> None:
        """Insert `count` empty columns before column `before` (1-based); later columns shift right with their values."""
        sid = self._sheet_id(title)
        if sid is None or count < 1:
            return
        self._batch([{"insertDimension": {"range": {"sheetId": sid, "dimension": "COLUMNS",
                                                    "startIndex": before - 1, "endIndex": before - 1 + count},
                                          "inheritFromBefore": False}}], retry_safe=False)

    def delete_columns(self, title: str, column_numbers: list[int]) -> None:
        """Delete whole columns (1-based) server-side; the columns to their right shift left with their values."""
        sid = self._sheet_id(title)
        if sid is None or not column_numbers:
            return
        self._batch([{"deleteDimension": {"range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": n - 1,
                                                    "endIndex": n}}}
                     for n in sorted(set(column_numbers), reverse=True)], retry_safe=False)

    def move_rows(self, title: str, moves: list[tuple[int, int]]) -> None:
        """Move rows server-side, in order, in one atomic batch: (from row, to row), 1-based, each in the
        coordinates left by the moves before it. Cell values move with their row and are never rewritten."""
        sid = self._sheet_id(title)
        if sid is None or not moves:
            return
        self._batch([{"moveDimension": {
            "source": {"sheetId": sid, "dimension": "ROWS", "startIndex": a - 1, "endIndex": a},
            "destinationIndex": b - 1 if b < a else b}} for a, b in moves], retry_safe=False)

    def row_colors(self, title: str, rules: list[tuple[str, dict]], columns: int) -> bool:
        """Make the tab's conditional formatting exactly `rules`: (custom formula for row 2, background colour),
        applied to every data row, first match wins. The colour then follows a row's cells: it changes the
        moment anyone (n8n included) writes the cell the formula reads. Returns True when the rules changed."""
        sid = self._sheet_id(title)
        if sid is None:
            return False
        meta = self.gs._request("GET", f"{API}/{quote(self.gs.spreadsheet_id, safe='')}",
                                params={"fields": "sheets(properties.sheetId,conditionalFormats)"})
        current = next((s.get("conditionalFormats") or [] for s in meta.get("sheets") or []
                        if (s.get("properties") or {}).get("sheetId") == sid), [])

        def key(formula, color):
            return formula, tuple(round(float(color.get(c, 0)), 2) for c in ("red", "green", "blue"))
        have = [key(((r.get("booleanRule") or {}).get("condition") or {}).get("values", [{}])[0].get("userEnteredValue"),
                    ((r.get("booleanRule") or {}).get("format") or {}).get("backgroundColor") or {}) for r in current]
        if have == [key(f, c) for f, c in rules]:
            return False
        reqs = [{"deleteConditionalFormatRule": {"sheetId": sid, "index": 0}} for _ in current]
        reqs += [{"addConditionalFormatRule": {"index": i, "rule": {
            "ranges": [{"sheetId": sid, "startRowIndex": 1, "startColumnIndex": 0, "endColumnIndex": columns}],
            "booleanRule": {"condition": {"type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": f}]},
                            "format": {"backgroundColor": c}}}}} for i, (f, c) in enumerate(rules)]
        self._batch(reqs, retry_safe=True)
        return True

    def layout(self, title: str, columns, widths: dict, hidden, yes_no) -> None:
        """Bold frozen header, one line per row, column widths, hidden key column, Yes/No dropdowns."""
        sid = self._sheet_id(title)
        if sid is None:
            return
        rows = int((self.gs._grid.get(title) or {}).get("rowCount") or 1000)
        reqs = [
            {"updateSheetProperties": {"properties": {"sheetId": sid, "gridProperties": {"frozenRowCount": 1,
                                                                                         "frozenColumnCount": 0}},
                                       "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount"}},
            {"repeatCell": {"range": {"sheetId": sid, "startRowIndex": 1, "endRowIndex": rows},
                            "cell": {"userEnteredFormat": {"wrapStrategy": "CLIP", "verticalAlignment": "MIDDLE"}},
                            "fields": "userEnteredFormat.wrapStrategy,userEnteredFormat.verticalAlignment"}},
            {"repeatCell": {"range": {"sheetId": sid, "startRowIndex": 0, "endRowIndex": 1},
                            "cell": {"userEnteredFormat": {
                                "wrapStrategy": "CLIP", "verticalAlignment": "MIDDLE",
                                "backgroundColor": {"red": 0.91, "green": 0.93, "blue": 0.96},
                                "textFormat": {"bold": True}}},
                            "fields": "userEnteredFormat(wrapStrategy,verticalAlignment,backgroundColor,textFormat.bold)"}},
            {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "ROWS", "startIndex": 0,
                                                     "endIndex": 1},
                                           "properties": {"pixelSize": 32}, "fields": "pixelSize"}},
            {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "ROWS", "startIndex": 1,
                                                     "endIndex": rows},
                                           "properties": {"pixelSize": 24}, "fields": "pixelSize"}}]
        for i, name in enumerate(columns):
            reqs.append({"updateDimensionProperties": {
                "range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
                "properties": {"pixelSize": widths.get(name, 140), "hiddenByUser": name in hidden},
                "fields": "pixelSize,hiddenByUser"}})
            if name in yes_no:
                reqs.append({"setDataValidation": {
                    "range": {"sheetId": sid, "startRowIndex": 1, "endRowIndex": rows, "startColumnIndex": i,
                              "endColumnIndex": i + 1},
                    "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": "Yes"},
                                                                             {"userEnteredValue": "No"}]},
                             "showCustomUi": True, "strict": False}}})
        self._batch(reqs, retry_safe=True)
