import json

import pytest
from fastapi.testclient import TestClient

from insightagent import config


@pytest.fixture
def client(monkeypatch, isolated_data_dir):
    monkeypatch.setenv("MAX_RUNS_PER_IP_PER_DAY", "2")
    config.get_settings.cache_clear()
    import importlib

    import insightagent.api.app as appmod
    import insightagent.api.runs as runsmod

    appmod = importlib.reload(appmod)
    from tests.test_agent import _good_script
    key = json.loads((config.REPO_ROOT / "samples" / "shopco.answers.json").read_text())
    from insightagent.llm.fake import FakeProvider
    monkeypatch.setattr(runsmod, "get_provider", lambda s: FakeProvider(_good_script(key)))
    return TestClient(appmod.app)


def test_health_and_samples(client):
    assert client.get("/api/health").json()["status"] == "ok"
    s = client.get("/api/samples").json()
    assert [x["key"] for x in s] == ["shopco", "subscriptions", "tickets"]
    assert s[0]["dataset_id"] == "sample-shopco" and s[0]["rows"] > 30000
    prof = client.get("/api/datasets/sample-shopco/profile").json()
    assert prof["table"] == "shopco_sales"


def test_upload_validation(client, sales_csv):
    r = client.post("/api/datasets", files={"file": ("notes.pdf", b"x", "application/pdf")})
    assert r.status_code == 400
    r = client.post("/api/datasets", files={"file": ("Shop Sales.csv", sales_csv.read_bytes(), "text/csv")})
    assert r.status_code == 200 and r.json()["rows"] == 4 and r.json()["profile"]["column_count"] == 5


def test_run_stream_report_pdf_and_limits(client):
    client.get("/api/samples")
    rid = client.post("/api/runs", json={"dataset_id": "sample-shopco", "question": "Why did revenue drop?"}).json()["run_id"]
    events = []
    with client.stream("GET", f"/api/runs/{rid}/events") as r:
        for line in r.iter_lines():
            if line.startswith("data:") and line[5:].strip() != "{}":
                events.append(json.loads(line[5:]))
    types = [e["type"] for e in events]
    assert types[0] == "run_started" and types[-1] == "done" and "query_result" in types
    rec = client.get(f"/api/runs/{rid}").json()
    assert rec["status"] == "completed" and rec["report"]["findings"]
    pdf = client.get(f"/api/runs/{rid}/report.pdf")
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"

    # per-visitor daily limit (2 in this test)
    client.post("/api/runs", json={"dataset_id": "sample-shopco", "question": "Second question here"})
    import time
    time.sleep(1.5)
    r = client.post("/api/runs", json={"dataset_id": "sample-shopco", "question": "Third question here"})
    assert r.status_code == 429 and "Daily limit" in r.json()["detail"]


def test_unknown_things_404(client):
    assert client.get("/api/runs/nope123").status_code == 404
    assert client.get("/api/datasets/nope/profile").status_code == 400
    assert client.post("/api/runs", json={"dataset_id": "x", "question": "hi"}).status_code == 422


def test_parallel_sample_requests_build_each_sample_once(client):
    # Regression: two simultaneous /api/samples calls used to race and delete each other's database.
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda _: client.get("/api/samples").status_code, range(4)))
    assert codes == [200] * 4
    for s in client.get("/api/samples").json():
        assert client.get(f"/api/datasets/{s['dataset_id']}/profile").status_code == 200


def test_client_ip_ignores_visitor_written_forwarded_entries():
    from starlette.requests import Request

    from insightagent.api.app import _client_ip

    def req(headers):
        return Request({"type": "http", "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
                        "client": ("10.0.0.9", 1234)})

    assert _client_ip(req({"x-forwarded-for": "1.2.3.4, 203.0.113.7"})) == "203.0.113.7"  # faked first entry ignored
    assert _client_ip(req({"cf-connecting-ip": "198.51.100.2", "x-forwarded-for": "1.2.3.4"})) == "198.51.100.2"
    assert _client_ip(req({})) == "10.0.0.9"


def test_run_refused_up_front_when_ai_is_not_configured(client, monkeypatch):
    import insightagent.api.runs as runsmod
    from insightagent.llm.base import LLMError

    def no_key(_s):
        raise LLMError("GEMINI_API_KEY is not set.")

    monkeypatch.setattr(runsmod, "get_provider", no_key)
    sample = client.get("/api/samples").json()[0]
    r = client.post("/api/runs", json={"dataset_id": sample["dataset_id"], "question": "Why did revenue drop?"})
    assert r.status_code == 503 and "not available" in r.json()["detail"]
