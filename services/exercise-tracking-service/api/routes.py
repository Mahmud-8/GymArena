"""IExerciseTracking slice: repetition counts, movement cues and pause recovery (US-02, US-04)."""
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, HTTPException, Path as PathParam, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import Counter
from pydantic import BaseModel, ConfigDict, Field

from gymarena_runtime import create_app
from gymarena_runtime.app import DatabaseSettings
from application.tracking import TrackingService
from domain.models import NotReliable, PoseFrame, StreamConflict, UnknownStream
from infrastructure.repository import SqlTrackingStore

CONFIG = {
    "folder": "exercise-tracking-service", "name": "Exercise Tracking Management", "interface": "IExerciseTracking",
    "requirements": "FR-01, FR-02",
    "tables": ["exercise_configs", "phase_rules", "tracking_diagnostics", "tracking_streams", "accepted_repetitions"],
    "views": [], "dependencies": {}, "external_interfaces": ["ICameraFeed"],
    "implemented_operations": ["assign", "submit_frame", "pause", "resume", "session"],
}

REPETITIONS = Counter("gymarena_repetitions_accepted_total", "Accepted full repetitions", ["exercise", "position"])

Position = PathParam(ge=1, le=2, description="Assigned floor position (1 or 2).")


class AssignmentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    position: int = Field(ge=1, le=2)
    member_id: UUID
    exercise: Literal["SQUAT", "JUMPING_JACK"]


class FrameBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    knee_angle: float = Field(ge=0, le=180)
    arms_up: bool
    feet_apart: bool
    visibility: float = Field(ge=0, le=1)


class ParticipantView(BaseModel):
    position: int
    member_id: UUID
    exercise: str
    accepted_count: int
    counter_state: str
    active: bool
    reliable: bool
    last_cue: str | None


class CueView(BaseModel):
    code: str
    text: str


class FrameView(BaseModel):
    position: int
    accepted_count: int
    repetition_accepted: bool
    reliable: bool
    cue: CueView | None
    events: list[str]


class DiagnosticView(BaseModel):
    reason_code: str
    position: int | None
    observed_at: datetime


class SessionView(BaseModel):
    session_id: UUID
    active: bool
    all_reliable: bool
    participants: list[ParticipantView]
    diagnostics: list[DiagnosticView]


class ControlView(BaseModel):
    events: list[str]
    session: SessionView


def participant(stream) -> dict:
    return {"position": stream.position, "member_id": stream.member_id, "exercise": stream.exercise,
            "accepted_count": stream.accepted_count, "counter_state": stream.counter_state.value,
            "active": stream.active, "reliable": stream.reliable, "last_cue": stream.last_cue}


class ExerciseTrackingApi:
    def __init__(self, tracking: TrackingService):
        self.tracking = tracking
        self.router = router = APIRouter(prefix="/api/tracking", tags=["exercise tracking"])

        @router.post("/sessions/{session_id}/participants", response_model=ParticipantView, status_code=201)
        def assign(session_id: UUID, body: AssignmentBody, response: Response):
            stream, created = tracking.assign(session_id, body.position, body.member_id, body.exercise)
            if not created:
                response.status_code = 200
            return participant(stream)

        @router.post("/sessions/{session_id}/participants/{position}/frames", response_model=FrameView)
        def frame(session_id: UUID, body: FrameBody, position: int = Position):
            result = tracking.submit_frame(session_id, position, PoseFrame(
                body.knee_angle, body.arms_up, body.feet_apart, body.visibility))
            return {"position": position, "accepted_count": result.stream.accepted_count,
                    "repetition_accepted": result.repetition_accepted, "reliable": result.stream.reliable,
                    "cue": {"code": result.cue.code, "text": result.cue.text} if result.cue else None,
                    "events": [e.value for e in result.events]}

        @router.post("/sessions/{session_id}/pause", response_model=ControlView)
        def pause(session_id: UUID):
            events = tracking.pause(session_id)
            return {"events": [e.value for e in events], "session": self.view(session_id)}

        @router.post("/sessions/{session_id}/resume", response_model=ControlView)
        def resume(session_id: UUID):
            events = tracking.resume(session_id)
            return {"events": [e.value for e in events], "session": self.view(session_id)}

        @router.get("/sessions/{session_id}", response_model=SessionView)
        def session(session_id: UUID):
            return self.view(session_id)

    def view(self, session_id: UUID) -> dict:
        snapshot = self.tracking.session(session_id)
        return {"session_id": session_id, "active": snapshot.active, "all_reliable": snapshot.all_reliable,
                "participants": [participant(s) for s in snapshot.streams], "diagnostics": snapshot.diagnostics}


store = SqlTrackingStore(DatabaseSettings.from_environment())


@asynccontextmanager
async def lifespan(_app):
    store.migrate()
    yield


app = create_app(CONFIG, lifespan=lifespan)
service = TrackingService(store, on_repetition=lambda s: REPETITIONS.labels(s.exercise, str(s.position)).inc())
app.include_router(ExerciseTrackingApi(service).router)


@app.exception_handler(UnknownStream)
async def unknown_stream(_request, _error):
    return JSONResponse(status_code=404, content={"detail": "No participant is assigned to that session position."})


@app.exception_handler(StreamConflict)
async def stream_conflict(_request, _error):
    return JSONResponse(status_code=409, content={"detail": "That position or member is already assigned differently in this session."})


@app.exception_handler(NotReliable)
async def not_reliable(_request, _error):
    return JSONResponse(status_code=409, content={"detail": "Counting stays paused until every assigned position is tracked again."})


@app.exception_handler(ValueError)
async def invalid_frame(_request, error):
    return JSONResponse(status_code=422, content={"detail": str(error)})


@app.exception_handler(psycopg.Error)
async def unavailable_database(_request, _error):
    return JSONResponse(status_code=503, content={"detail": "Tracking data is temporarily unavailable; please retry."})


web_root = Path(os.environ.get("GYMARENA_TRACKING_WEB_ROOT", "/app/web"))
if web_root.is_dir():
    app.mount("/display", StaticFiles(directory=web_root, html=True), name="display")
