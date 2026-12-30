"""HTTP API with server-sent events: uvicorn api:app

POST /v1/reports streams one run. Events, in order of appearance:
  session  {"session_id"}                    send it back with the next request to follow up
  stage    {"stage", "name", "seconds"}      an agent finished
  token    {"part", "stage", "text"}         draft text as it is written; part is a section id or "revision"
  done     {"title", "score", "markdown"}    the finished document
  error    {"message"}

Every route under /v1 needs the header X-API-Key to match API_KEY. Without API_KEY those routes are closed.
"""
from __future__ import annotations

import hmac
import json
import logging
import os
import threading
from datetime import date
from typing import Iterator, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Path, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from sourcewright import config, graph, limits, memory, storage, timing
from sourcewright.models import Format

log = logging.getLogger(__name__)
app = FastAPI(title="Sourcewright API", version="1.0")


def require_key(x_api_key: str = Header(default="")) -> None:
    expected = os.getenv("API_KEY", "")
    if not expected:
        raise HTTPException(503, "The API is not enabled on this server. Set API_KEY.")
    if not hmac.compare_digest(x_api_key.encode(), expected.encode()):
        raise HTTPException(401, "Missing or wrong X-API-Key.")


class ReportRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=config.MAX_TOPIC_CHARS)
    format: Format = "article"
    session_id: Optional[str] = Field(default=None, pattern=memory.SESSION_ID)
    target_score: int = Field(default=8, ge=0, le=10)
    max_revisions: int = Field(default=1, ge=0, le=config.MAX_REVISIONS)
    always_research: bool = True
    as_of: Optional[date] = None


def event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


def run_events(inputs: dict, session_id: str) -> Iterator[str]:
    names = {key: name for key, name, _ in graph.STAGES}
    yield event("session", {"session_id": session_id})
    outline, review = None, None
    try:
        for kind, stage, update in graph.stream_events(inputs):
            if kind == "token":
                yield event("token", {"stage": stage, **update})
                continue
            seconds = sum(timing.by_stage(update.get("timings", [])).values())
            yield event("stage", {"stage": stage, "name": names[stage], "seconds": round(seconds, 2)})
            outline = update.get("plan", outline)
            review = update.get("best_review", review)
            if stage == "finish":
                title = outline.title
                memory.remember(session_id, inputs["topic"], title, [s.title for s in outline.sections])
                yield event("done", {"title": title, "score": review.score if review else None,
                                     "markdown": update["final"]})
    except RuntimeError as error:  # the pipeline's own messages, written for the person asking
        log.warning("run stopped: %s", error)
        yield event("error", {"message": str(error)})
    except Exception as error:
        log.warning("run failed: %s", type(error).__name__)
        yield event("error", {"message": "The run failed. Try again."})


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/v1/reports", dependencies=[Depends(require_key)])
def create_report(body: ReportRequest, request: Request) -> StreamingResponse:
    if not os.getenv("OPENAI_API_KEY"):
        raise HTTPException(503, "OPENAI_API_KEY is not set on the server.")
    session_id = body.session_id or memory.new_session_id()
    try:
        inputs = graph.request(
            body.topic, format=body.format, as_of=body.as_of.isoformat() if body.as_of else None,
            target_score=body.target_score, max_revisions=body.max_revisions,
            always_research=body.always_research, owner=memory.owner_for(session_id),
            history=memory.history(session_id),
        )
    except ValueError as error:
        raise HTTPException(422, str(error))

    # A free slot first, then the counted limit, the same order as the web app.
    slot = limits.slot("run", size=config.max_concurrent_runs())
    try:
        slot.__enter__()
    except limits.Busy as busy:
        raise HTTPException(503, str(busy))
    held = threading.Lock()

    def release() -> None:
        if held.acquire(blocking=False):  # once, whichever of the two endings comes first
            slot.__exit__(None, None, None)

    ip = limits.pick_ip(request.headers, request.client.host if request.client else None)
    refusal = limits.take(limits.RUN_LIMITS, ip=ip)
    if refusal:
        release()
        raise HTTPException(429, refusal)
    storage.purge()
    memory.purge()

    def stream() -> Iterator[str]:
        try:
            yield from run_events(inputs, session_id)
        finally:
            release()

    return StreamingResponse(stream(), media_type="text/event-stream", background=BackgroundTask(release),
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


SessionId = Path(pattern=memory.SESSION_ID)


@app.get("/v1/sessions/{session_id}", dependencies=[Depends(require_key)])
def read_session(session_id: str = SessionId) -> dict:
    return {"session_id": session_id, "turns": memory.history(session_id)}


@app.delete("/v1/sessions/{session_id}", dependencies=[Depends(require_key)])
def delete_session(session_id: str = SessionId) -> dict:
    memory.forget(session_id)
    return {"deleted": True}
