"""InsightAgent web API (FastAPI).

Run locally:  uvicorn insightagent.api.app:app --reload --port 8000
Docs:         http://localhost:8000/docs
"""
from __future__ import annotations

import asyncio
import json
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from insightagent import __version__
from insightagent.api import runs as runs_module
from insightagent.api.runs import RunLimitError, RunManager
from insightagent.config import get_settings
from insightagent.data.profile import profile_dataset
from insightagent.llm.base import LLMError
from insightagent.data.store import (SUPPORTED_EXTENSIONS, DatasetError, get_dataset, ingest_file, list_datasets,
                                     open_readonly)
from insightagent.report.pdf import build_pdf

settings = get_settings()
app = FastAPI(title="InsightAgent API", version=__version__,
              description="AI data analyst: read-only SQL tools, live agent trace, evidence-linked reports.")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_methods=["GET", "POST"],
                   allow_headers=["*"])
runs = RunManager(settings)

DEMO_DIR = settings.samples_dir / "demo_runs"
_sample_lock = threading.Lock()  # two requests must not build the same sample database at once


# ------------------------------------------------------------------ helpers
def _catalog() -> list[dict[str, Any]]:
    path = settings.samples_dir / "catalog.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def _sample_dataset(key: str):
    """Sample datasets are ingested once, with a fixed id, and reused."""
    entry = next((c for c in _catalog() if c["key"] == key), None)
    if entry is None:
        raise HTTPException(404, f"Unknown sample '{key}'.")
    ds_id = f"sample-{key}"
    with _sample_lock:
        try:
            return get_dataset(ds_id)
        except DatasetError:
            return ingest_file(settings.samples_dir / entry["file"], entry["table_name"], source="sample",
                               dataset_id=ds_id)


def _profile(ds) -> dict[str, Any]:
    con = open_readonly(ds)
    try:
        return profile_dataset(con, ds)
    finally:
        con.close()


def _client_ip(request: Request) -> str:
    """Best-effort visitor IP for the per-visitor limit.

    The FIRST X-Forwarded-For entry is written by the visitor and can be faked, so it is not used. A header set
    by the hosting edge (CF-Connecting-IP) is preferred, else the LAST X-Forwarded-For entry (appended by the
    nearest proxy). The global daily cap still bounds cost if this is ever bypassed.
    """
    edge = request.headers.get("cf-connecting-ip", "").strip()
    if edge:
        return edge
    fwd = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if fwd:
        return fwd[-1]
    return request.client.host if request.client else "unknown"


@app.exception_handler(DatasetError)
async def dataset_error(_: Request, exc: DatasetError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


# ------------------------------------------------------------------ meta
@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "version": __version__, "provider": settings.llm_provider,
            "model": settings.llm_model or "(default)", "live_runs_enabled": settings.live_runs_enabled,
            "limits": {"max_llm_calls": settings.max_llm_calls, "max_queries": settings.max_queries,
                       "max_run_seconds": settings.max_run_seconds, "max_upload_mb": settings.max_upload_mb,
                       "max_runs_per_ip_per_day": settings.max_runs_per_ip_per_day}}


# ------------------------------------------------------------------ datasets
@app.get("/api/samples")
def samples() -> list[dict[str, Any]]:
    out = []
    for c in _catalog():
        ds = _sample_dataset(c["key"])
        out.append({**{k: c[k] for k in ("key", "title", "description", "questions", "synthetic")},
                    "dataset_id": ds.id, "rows": ds.row_count, "columns": len(ds.columns), "table": ds.table})
    return out


@app.post("/api/datasets")
async def upload(file: UploadFile = File(...)) -> dict[str, Any]:
    name = Path(file.filename or "upload.csv").name
    if Path(name).suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise HTTPException(400, "Please upload a CSV or Excel (.xlsx) file.")
    limit = settings.max_upload_mb * 1024 * 1024
    await asyncio.to_thread(cleanup_uploads)
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / name
        size = 0
        with dest.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"File is larger than {settings.max_upload_mb} MB.")
                out.write(chunk)
        ds = await asyncio.to_thread(ingest_file, dest, name, source="upload")
    return {"dataset_id": ds.id, "name": ds.name, "table": ds.table, "rows": ds.row_count,
            "profile": await asyncio.to_thread(_profile, ds)}


@app.get("/api/datasets/{dataset_id}/profile")
def dataset_profile(dataset_id: str) -> dict[str, Any]:
    return _profile(get_dataset(dataset_id))


# ------------------------------------------------------------------ runs
class RunRequest(BaseModel):
    dataset_id: str
    question: str = Field(min_length=5, max_length=500)


@app.post("/api/runs")
def start_run(body: RunRequest, request: Request) -> dict[str, Any]:
    ds = get_dataset(body.dataset_id)
    if settings.live_runs_enabled:
        try:  # refuse up front (and don't use up a daily run) if the AI provider isn't configured
            runs_module.get_provider(settings)
        except LLMError as e:
            raise HTTPException(503, f"Live analysis is not available right now: {e} "
                                     "You can still watch a recorded run.") from e
    try:
        live = runs.start(ds, body.question, _client_ip(request))
    except RunLimitError as e:
        raise HTTPException(429, str(e)) from e
    return {"run_id": live.id}


@app.get("/api/runs/{run_id}/events")
async def run_events(run_id: str, request: Request) -> EventSourceResponse:
    live = runs.get(run_id)
    if live is None:
        raise HTTPException(404, "Run not found (it may have finished long ago: fetch /api/runs/{id}).")

    async def stream():
        sent = int(request.headers.get("last-event-id") or 0)
        while True:
            if await request.is_disconnected():
                return
            new = await asyncio.to_thread(runs.wait_events, live, sent, 10.0)
            for ev in new:
                sent += 1
                yield {"id": str(sent), "event": "agent", "data": json.dumps(ev, default=str)}
            if live.done and sent >= len(live.events):
                return
            if not new:
                yield {"event": "ping", "data": "{}"}

    return EventSourceResponse(stream())


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    live = runs.get(run_id)
    if live is not None and not live.done:
        return {"id": run_id, "status": "running", "events": live.events}
    rec = runs.load_record(run_id) or _demo_record(run_id)
    if rec is None and live is not None:  # finished without a saved record (e.g. a setup error)
        done = next((e for e in reversed(live.events) if e.get("type") == "done"), {})
        return {"id": run_id, "status": done.get("status", "failed"), "stop_reason": done.get("stop_reason", ""),
                "error": done.get("error", ""), "events": live.events, "report": None}
    if rec is None:
        raise HTTPException(404, "Run not found.")
    return rec


@app.get("/api/runs/{run_id}/report.pdf")
def run_pdf(run_id: str) -> Response:
    rec = runs.load_record(run_id) or _demo_record(run_id)
    if rec is None or not rec.get("report"):
        raise HTTPException(404, "No report for this run.")
    pdf = build_pdf(rec)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="insightagent-{run_id}.pdf"'})


# ------------------------------------------------------------------ recorded demo runs (no AI calls)
def _demo_record(run_id: str) -> dict[str, Any] | None:
    path = DEMO_DIR / f"{run_id}.json"
    if run_id.replace("-", "").isalnum() and path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


@app.get("/api/demo/runs")
def demo_runs() -> list[dict[str, Any]]:
    out = []
    for p in sorted(DEMO_DIR.glob("*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        out.append({"id": r["id"], "question": r["question"], "dataset_name": r["dataset_name"],
                    "status": r["status"], "model": f"{r['provider']}/{r['model']}",
                    "stats": r.get("stats", {}), "grounding": r.get("grounding", {})})
    return out


# ------------------------------------------------------------------ evaluation results (static file)
@app.get("/api/eval")
def eval_results() -> dict[str, Any]:
    path = settings.samples_dir.parent / "eval" / "results" / "summary.json"
    if not path.exists():
        return {"available": False}
    return {"available": True, **json.loads(path.read_text(encoding="utf-8"))}


@app.get("/api/datasets")
def datasets() -> list[dict[str, Any]]:
    return [{"dataset_id": d.id, "name": d.name, "rows": d.row_count, "source": d.source}
            for d in list_datasets() if d.source == "sample"]


def cleanup_uploads(max_age_hours: int = 6) -> int:
    """Remove old uploaded datasets (free hosting has little disk). Returns how many were removed."""
    import time

    removed = 0
    for d in list_datasets():
        if d.source == "upload" and (time.time() - d.db_path.stat().st_mtime) > max_age_hours * 3600:
            shutil.rmtree(d.dir, ignore_errors=True)
            removed += 1
    return removed
