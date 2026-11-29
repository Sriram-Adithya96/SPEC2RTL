"""FastAPI application consumed by the Vite frontend."""

import json
import queue
import time
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from api.services.runner import AGENT_FILES, manager

app = FastAPI(title="Spec2RTL API", docs_url="/api/docs", openapi_url="/api/openapi.json")

ALLOWED_SUFFIXES = {".pdf", ".docx"}


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/runs")
def list_runs() -> dict:
    return {"runs": manager.list_runs()}


@app.post("/api/runs", status_code=202)
async def create_run(file: Annotated[UploadFile, File()]) -> dict:
    filename = Path(file.filename or "specification").name
    if Path(filename).suffix.lower() not in ALLOWED_SUFFIXES:
        raise HTTPException(400, "Upload a PDF or DOCX specification.")
    payload = await file.read()
    if not payload:
        raise HTTPException(400, "The uploaded specification is empty.")
    return manager.create_run(filename, payload)


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict:
    try:
        run = manager.get_run(run_id)
    except KeyError:
        run = None
    if run is None:
        raise HTTPException(404, "Run not found.")
    return run


@app.get("/api/runs/{run_id}/outputs")
def list_outputs(run_id: str) -> dict:
    try:
        return manager.output_index(run_id)
    except KeyError:
        raise HTTPException(404, "Run not found.") from None


@app.get("/api/runs/{run_id}/outputs/{agent_id}")
def get_agent_output(run_id: str, agent_id: str) -> FileResponse:
    aliases = {"decomposer": "decomposer", "verification": "rtl_verification"}
    key = aliases.get(agent_id, agent_id)
    filename = AGENT_FILES.get(key)
    if filename is None:
        raise HTTPException(404, "Unknown agent output.")
    try:
        path = manager.output_file(run_id, filename)
    except (KeyError, FileNotFoundError):
        raise HTTPException(404, "This output is not available yet.") from None
    return FileResponse(path, media_type="application/json")


@app.get("/api/runs/{run_id}/download/{filename}")
def download_output(run_id: str, filename: str) -> FileResponse:
    try:
        path = manager.output_file(run_id, filename)
    except (KeyError, FileNotFoundError):
        raise HTTPException(404, "Output file not found.") from None
    return FileResponse(path, filename=filename)


@app.get("/api/runs/{run_id}/events")
def run_events(run_id: str) -> StreamingResponse:
    try:
        subscriber = manager.subscribe(run_id)
    except KeyError:
        raise HTTPException(404, "Run not found.") from None

    def stream():
        try:
            while True:
                try:
                    event = subscriber.get(timeout=15)
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                except queue.Empty:
                    yield ": heartbeat\n\n"
        finally:
            manager.unsubscribe(run_id, subscriber)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
