import httpx
import pytest
import json

from scripts.integrations.google_sheets import GoogleSheetsStore
from scripts.persistence.store import StorageUnavailable
from scripts.research.config_loader import build_selection_context


def test_rate_limit_retries_are_bounded():
    cfg = build_selection_context()["persistence"]
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "0"})
    store = GoogleSheetsStore(cfg, "test", lambda refresh: "token", timeout=1,
                              transport=httpx.MockTransport(handler), sleep=lambda _: None)
    with pytest.raises(StorageUnavailable, match="rate limit"):
        store.check()
    assert len(calls) == cfg["google_sheets"]["max_attempts"]


def test_non_idempotent_sheet_creation_is_not_retried_on_timeout():
    cfg = build_selection_context()["persistence"]
    calls = []
    def handler(request):
        calls.append(request)
        raise httpx.ReadTimeout("uncertain", request=request)
    store = GoogleSheetsStore(cfg, "test", lambda refresh: "token", timeout=1,
                              transport=httpx.MockTransport(handler), sleep=lambda _: None)
    with pytest.raises(StorageUnavailable, match="outcome is uncertain"):
        store._create_worksheets(["Topic Backlog"])
    assert len(calls) == 1
    assert calls[0].url.path.endswith("/test:batchUpdate")


def test_missing_credentials_do_not_fall_back():
    cfg = build_selection_context()["persistence"]
    with pytest.raises(StorageUnavailable, match="not configured"):
        GoogleSheetsStore.from_env(cfg, env={})


def test_google_sheets_batches_reads_and_writes():
    cfg = build_selection_context()["persistence"]
    requests = []
    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/values:batchGet"):
            return httpx.Response(200, json={"valueRanges": [{"values": [["a"]]}, {"values": [["b"]]}]})
        if request.url.path.endswith("/values:batchUpdate"):
            return httpx.Response(200, json={"totalUpdatedRows": 2})
        return httpx.Response(200, json={"properties": {"title": "LinkedIn Content Automation"},
              "sheets": [{"properties": {"title": title, "sheetId": index,
                           "gridProperties": {"rowCount": 1000, "columnCount": 100}}}
                         for index, title in enumerate(cfg["worksheets"].values())]})
    store = GoogleSheetsStore(cfg, "fixture", lambda refresh: "token", timeout=1,
                              transport=httpx.MockTransport(handler))
    store.check()
    values = store._read_raw(["Topic Backlog", "Publishing Queue"])
    assert values["Topic Backlog"] == [["a"]]
    store._write_raw("Topic Backlog", None, {0: ["one"], 1: ["two"]})
    assert len(requests) == 3
    assert requests[-1].url.path.endswith("/values:batchUpdate")


def test_mocked_worksheet_initialization_is_idempotent():
    cfg = build_selection_context()["persistence"]
    rows = {}
    calls = []
    def handler(request):
        calls.append(request)
        path = request.url.path
        if path.endswith("/fixture:batchUpdate"):
            for operation in json.loads(request.content)["requests"]:
                if "addSheet" in operation:
                    rows[operation["addSheet"]["properties"]["title"]] = []
            return httpx.Response(200, json={})
        if path.endswith("/fixture/values:batchGet"):
            ranges = request.url.params.get_list("ranges")
            return httpx.Response(200, json={"valueRanges": [{"values": rows[r.split("'!")[0][1:]]} for r in ranges]})
        if path.endswith("/fixture/values:batchUpdate"):
            for entry in json.loads(request.content)["data"]:
                title = entry["range"].split("'!")[0][1:]
                rows[title] = entry["values"]
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"properties": {"title": "LinkedIn Content Automation"},
              "sheets": [{"properties": {"title": title, "sheetId": index,
                           "gridProperties": {"rowCount": 1000, "columnCount": 100}}}
                         for index, title in enumerate(rows)]})
    store = GoogleSheetsStore(cfg, "fixture", lambda refresh: "token", timeout=1,
                              transport=httpx.MockTransport(handler))
    store.check()
    first = store.ensure_worksheets()
    second = store.ensure_worksheets()
    assert len(first["created"]) == 5
    assert not second["created"] and len(second["ok"]) == 5
    updates = [json.loads(r.content)["requests"] for r in calls if r.url.path.endswith("/fixture:batchUpdate")]
    assert sum(any("addSheet" in op for op in u) for u in updates) == 1
    # new tabs get the readable layout once (one line per row, frozen header); the second call changes nothing
    layout = [u for u in updates if any("repeatCell" in op for op in u)]
    assert len(layout) == 1 and first["layout_applied"] and "layout_applied" not in second
    assert any(op.get("repeatCell", {}).get("cell", {}).get("userEnteredFormat", {}).get("wrapStrategy") == "CLIP"
               for op in layout[0])
