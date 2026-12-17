"""ISessionControl slice: solo and 1v1 attempts with a common active timer (US-09 to US-12)."""
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import Counter
from pydantic import BaseModel, ConfigDict, Field

from gymarena_runtime import create_app
from gymarena_runtime.app import DatabaseSettings
from application.sessions import Entrant, SessionService, utc_now
from domain.models import InvalidSession, UnknownSession, WrongState
from infrastructure.clients import DependencyRefused, DependencyUnavailable, HttpChallenge, HttpScoring, HttpTracking
from infrastructure.repository import SqlSessionStore

CONFIG = {
    "folder": "session-service", "name": "Session Management", "interface": "ISessionControl",
    "requirements": "FR-05, FR-06",
    "tables": ["sessions", "session_participants", "participant_rule_snapshots", "session_interruptions", "session_outcomes"],
    "views": [], "dependencies": {"IMemberProfile": "http://member-service:8000", "IRecognition": "http://recognition-service:8000",
                                  "IExerciseTracking": "http://exercise-tracking-service:8000",
                                  "IChallenge": "http://challenge-service:8000", "IScoring": "http://scoring-service:8000"},
    "external_interfaces": [],
    "implemented_operations": ["create", "get", "start", "progress", "pause", "resume", "finish", "report_discomfort",
                               "close_unresolved", "outcome", "deliver_outcome", "recover"],
}

CLOSED = Counter("gymarena_sessions_closed_total", "Sessions closed by final status", ["status"])
Exercise = Literal["SQUAT", "JUMPING_JACK"]
log = logging.getLogger("gymarena.session")


class EntrantBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    member_id: UUID
    display_name: str = Field(min_length=1, max_length=120)
    position: int = Field(ge=1, le=2)


class CreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["SOLO", "LOCAL_1V1"]
    ranked: bool
    exercise: Exercise
    participants: list[EntrantBody] = Field(min_length=1, max_length=2)


class PauseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Literal["TRACKING_LOST", "POSITION_SWAP_UNCERTAIN"]
    position: int | None = Field(default=None, ge=1, le=2)


class ResumeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assignments_confirmed: bool
    confirmed_by: Literal["PARTICIPANTS", "TRAINER"]


class DiscomfortBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reported_by: Literal["PARTICIPANT", "TRAINER"]
    position: int | None = Field(default=None, ge=1, le=2)


class CloseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Literal["TRACKING_UNRESOLVED", "IDENTITY_UNRESOLVED"]


class RuleView(BaseModel):
    rule_version_id: UUID
    exercise: str
    level: int
    target_repetitions: int
    active_limit_ms: int
    reward_points: int
    timeout_deduction: int
    winner_rule: str


class ParticipantView(BaseModel):
    member_id: UUID
    display_name: str
    position: int
    assignment_id: UUID
    accepted_count: int
    target_reached_after_ms: int | None


class InterruptionView(BaseModel):
    reason: str
    member_id: UUID | None
    started_at: datetime
    resolved_at: datetime | None


class SessionView(BaseModel):
    session_id: UUID
    mode: str
    ranked: bool
    status: str
    rule: RuleView
    participants: list[ParticipantView]
    active_ms: int
    remaining_ms: int
    interruptions: list[InterruptionView]
    created_at: datetime | None
    ended_at: datetime | None


class OutcomeParticipant(BaseModel):
    member_id: UUID
    display_name: str
    repetitions: int
    target: int
    target_reached_after_ms: int | None


class OutcomeView(BaseModel):
    session_id: UUID
    status: str
    valid: bool
    ranked: bool
    exercise: str
    challenge_level: int
    active_ms: int
    time_limit_reached: bool
    interruption_reason: str | None
    stop_reported_by: str | None
    participants: list[OutcomeParticipant]
    scored: bool
    score_result: str | None


class RecoveryView(BaseModel):
    closed: list[UUID]


def session_view(session) -> dict:
    active = session.active_ms(utc_now())
    return {
        "session_id": session.session_id, "mode": session.mode, "ranked": session.ranked, "status": session.status,
        "rule": vars(session.rule), "active_ms": active, "remaining_ms": max(0, session.rule.active_limit_ms - active),
        "participants": [{"member_id": p.member_id, "display_name": p.display_name, "position": p.position,
                          "assignment_id": p.assignment_id, "accepted_count": p.accepted_count,
                          "target_reached_after_ms": p.reached_after_ms} for p in session.participants],
        "interruptions": [{"reason": i.reason, "member_id": i.member_id, "started_at": i.started_at,
                           "resolved_at": i.resolved_at} for i in session.interruptions],
        "created_at": session.created_at, "ended_at": session.ended_at,
    }


class SessionApi:
    def __init__(self, sessions: SessionService):
        self.router = router = APIRouter(prefix="/api", tags=["sessions"])

        @router.post("/sessions", response_model=SessionView, status_code=201)
        def create(body: CreateBody):
            entrants = [Entrant(p.member_id, p.display_name, p.position) for p in body.participants]
            return session_view(sessions.create(body.mode, body.ranked, body.exercise, entrants))

        @router.get("/sessions/{session_id}", response_model=SessionView)
        def get(session_id: UUID):
            return session_view(sessions.get(session_id))

        @router.post("/sessions/{session_id}/start", response_model=SessionView)
        def start(session_id: UUID):
            return session_view(sessions.start(session_id))

        @router.post("/sessions/{session_id}/progress", response_model=SessionView)
        def progress(session_id: UUID):
            return session_view(sessions.progress(session_id))

        @router.post("/sessions/{session_id}/pause", response_model=SessionView)
        def pause(session_id: UUID, body: PauseBody):
            return session_view(sessions.pause(session_id, body.reason, body.position))

        @router.post("/sessions/{session_id}/resume", response_model=SessionView)
        def resume(session_id: UUID, body: ResumeBody):
            return session_view(sessions.resume(session_id, body.assignments_confirmed))

        @router.post("/sessions/{session_id}/finish", response_model=SessionView)
        def finish(session_id: UUID):
            return session_view(sessions.finish(session_id))

        @router.post("/sessions/{session_id}/discomfort", response_model=SessionView)
        def discomfort(session_id: UUID, body: DiscomfortBody):
            return session_view(sessions.report_discomfort(session_id, body.reported_by, body.position))

        @router.post("/sessions/{session_id}/close", response_model=SessionView)
        def close(session_id: UUID, body: CloseBody):
            return session_view(sessions.close_unresolved(session_id, body.reason))

        @router.get("/sessions/{session_id}/outcome", response_model=OutcomeView)
        def outcome(session_id: UUID):
            return sessions.outcome(session_id)

        @router.post("/sessions/{session_id}/outcome/delivery", response_model=OutcomeView)
        def deliver(session_id: UUID):
            sessions.deliver(session_id)
            return sessions.outcome(session_id)

        @router.post("/session-recovery", response_model=RecoveryView)
        def recover():
            """The kiosk calls this after it restarts: its live attempts can no longer be trusted (AC-12.3)."""
            return {"closed": [s.session_id for s in sessions.recover_after_restart()]}


store = SqlSessionStore(DatabaseSettings.from_environment())
dependencies = CONFIG["dependencies"]
service = SessionService(
    store, HttpChallenge(os.environ.get("CHALLENGE_URL", dependencies["IChallenge"])),
    HttpTracking(os.environ.get("TRACKING_URL", dependencies["IExerciseTracking"])),
    HttpScoring(os.environ.get("SCORING_URL", dependencies["IScoring"])),
    on_closed=lambda s: CLOSED.labels(s.status).inc())


@asynccontextmanager
async def lifespan(_app):
    store.migrate()
    # One kiosk and one replica in Compose: a restart of this process is an application restart (AC-12.3).
    # Kubernetes runs two replicas, so there the kiosk calls POST /api/session-recovery instead.
    if os.environ.get("SESSION_RECOVER_ON_START", "false").lower() == "true":
        closed = service.recover_after_restart()
        log.info("Closed %d live session(s) after restart", len(closed))
    try:
        service.deliver_pending()
    except Exception:                       # Scoring may still be starting; the outcomes stay queued
        log.warning("Queued outcomes were not delivered at start-up", exc_info=True)
    yield


app = create_app(CONFIG, lifespan=lifespan)
app.include_router(SessionApi(service).router)


@app.exception_handler(InvalidSession)
async def invalid_session(_request, error):
    return JSONResponse(status_code=422, content={"detail": str(error)})


@app.exception_handler(WrongState)
async def wrong_state(_request, error):
    return JSONResponse(status_code=409, content={"detail": error.detail})


@app.exception_handler(UnknownSession)
async def unknown_session(_request, _error):
    return JSONResponse(status_code=404, content={"detail": "No session has that identifier."})


@app.exception_handler(DependencyRefused)
async def dependency_refused(_request, error):
    status = error.status if error.status in (404, 409, 422) else 409
    return JSONResponse(status_code=status, content={"detail": error.detail})


@app.exception_handler(DependencyUnavailable)
async def dependency_unavailable(_request, error):
    return JSONResponse(status_code=503, content={"detail": f"{error.service} did not answer; nothing was changed. Please retry."})


@app.exception_handler(psycopg.Error)
async def unavailable_database(_request, _error):
    return JSONResponse(status_code=503, content={"detail": "Session data is temporarily unavailable; please retry."})


web_root = Path(os.environ.get("GYMARENA_SESSION_WEB_ROOT", "/app/web"))
if web_root.is_dir():
    app.mount("/console", StaticFiles(directory=web_root, html=True), name="console")
