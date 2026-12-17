"""IScoring slice: score finalized outcomes once with valid winners (US-30), report approved activity,
and rank comparable results on the shared board and in the manager overview (US-32)."""
import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Header, Query, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import Counter
from pydantic import BaseModel, ConfigDict, Field

from gymarena_runtime import create_app
from gymarena_runtime.app import DatabaseSettings
from application.scoring import ScoringService
from domain.models import NotAuthorized, OutcomeConflict, ParticipantResult, SessionOutcome, UnknownSession
from infrastructure.members import HttpRegistrationFeed, HttpStaffCheck, MembersUnavailable
from infrastructure.repository import SqlScoringStore

CONFIG = {
    "folder": "scoring-service", "name": "Score Management", "interface": "IScoring", "requirements": "FR-15, FR-16",
    "tables": ["member_scores", "processed_sessions", "score_entries", "leaderboard_state", "leaderboard_outbox",
               "leaderboard_outbox_members", "registration_cursors"],
    "views": ["overall_leaderboard", "comparable_leaderboard"],
    "dependencies": {"IMemberProfile": "http://member-service:8000", "ISessionControl": "http://session-service:8000"},
    "external_interfaces": [],
    "implemented_operations": ["record_outcome", "result", "approved_summary", "history", "leaderboard", "rankings",
                               "board", "participation", "sync_registrations"],
}
log = logging.getLogger("gymarena.scoring")

OUTCOMES = Counter("gymarena_scored_outcomes_total", "Finalized outcomes by first-time or duplicate delivery",
                   ["status", "delivery"])
Exercise = Literal["SQUAT", "JUMPING_JACK"]


class ParticipantBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    member_id: UUID
    display_name: str = Field(min_length=1, max_length=120)
    repetitions: int = Field(ge=0)
    target: int = Field(gt=0)
    completion_points: int = Field(ge=0)
    timeout_deduction: int = Field(ge=0)
    target_reached_after_ms: int | None = Field(default=None, ge=0)


class OutcomeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: UUID
    status: Literal["VALID_COMPLETED", "INCOMPLETE", "STOPPED"]
    ranked: bool
    time_limit_reached: bool = False
    winner_rule: Literal["MOST_REPETITIONS", "FIRST_TO_TARGET"]
    exercise: Exercise
    challenge_level: int = Field(gt=0)
    rule_version_id: UUID
    participants: list[ParticipantBody] = Field(min_length=1, max_length=2)


class ReceiptView(BaseModel):
    session_id: UUID
    status: str
    result: str
    winner_member_id: UUID | None
    points: dict[UUID, int]
    ranked: bool
    applied: bool | None = None


class SummaryView(BaseModel):
    member_id: UUID
    approved_sessions: int
    total_points: int
    wins: int
    last_result_id: UUID
    last_session_at: datetime


class HistoryView(BaseModel):
    session_id: UUID
    status: str
    exercise: str
    challenge_level: int
    reached_target: bool
    delta: int
    created_at: datetime


class RankView(BaseModel):
    member_id: UUID
    display_name: str
    leaderboard_points: int
    position: int


class StandingView(BaseModel):
    position: int
    member_id: UUID
    display_name: str
    points: int


class BoardView(BaseModel):
    version: int
    standings: list[StandingView]


class ParticipationRow(BaseModel):
    member_id: UUID
    display_name: str
    approved_attempts: int
    points: int


class ParticipationView(BaseModel):
    members: list[ParticipationRow]
    standings: list[StandingView]


class SyncView(BaseModel):
    added: int


def receipt_view(receipt, applied=None) -> dict:
    return {"session_id": receipt.session_id, "status": receipt.status, "result": receipt.result,
            "winner_member_id": receipt.winner_member_id, "points": receipt.points, "ranked": receipt.ranked,
            "applied": applied}


class ScoringApi:
    def __init__(self, scoring: ScoringService):
        self.router = router = APIRouter(prefix="/api/scoring", tags=["scoring"])

        @router.post("/outcomes", response_model=ReceiptView, status_code=201)
        def record(body: OutcomeBody, response: Response):
            outcome = SessionOutcome(
                body.session_id, body.status, body.ranked, body.time_limit_reached, body.winner_rule, body.exercise,
                body.challenge_level, body.rule_version_id,
                tuple(ParticipantResult(**p.model_dump()) for p in body.participants))
            receipt, applied = scoring.record(outcome)
            OUTCOMES.labels(outcome.status, "first" if applied else "duplicate").inc()
            if not applied:
                response.status_code = 200
            return receipt_view(receipt, applied)

        @router.get("/sessions/{session_id}", response_model=ReceiptView)
        def result(session_id: UUID):
            return receipt_view(scoring.result(session_id))

        @router.get("/members/{member_id}/approved-summary", response_model=SummaryView,
                    responses={404: {"description": "No approved camera session is recorded for this member"}})
        def summary(member_id: UUID):
            found = scoring.approved_summary(member_id)
            if found is None:
                return JSONResponse(status_code=404, content={
                    "detail": "No recorded camera session for this member. This does not mean the member was absent."})
            return {"member_id": member_id, **found.__dict__}

        @router.get("/members/{member_id}/history", response_model=list[HistoryView])
        def history(member_id: UUID, exercise: Exercise, limit: Annotated[int, Query(ge=1, le=50)] = 10):
            return scoring.history(member_id, exercise, limit)

        @router.get("/leaderboard", response_model=list[RankView])
        def leaderboard(limit: Annotated[int, Query(ge=1, le=100)] = 20):
            return scoring.leaderboard(limit)

        @router.get("/rankings", response_model=list[StandingView])
        def rankings(exercise: Exercise, level: Annotated[int, Query(ge=1, le=10)]):
            """AC-32.1/32.2: comparable standings for one exercise and level."""
            return scoring.rankings(exercise, level)

        @router.get("/board", response_model=BoardView)
        def board():
            """AC-32.5/32.10: the shared monitor polls this and redraws only when the version changes."""
            version, standings = scoring.board()
            return {"version": version, "standings": standings}

        @router.get("/participation", response_model=ParticipationView)
        def participation(x_staff_key: Annotated[str, Header()] = ""):
            """AC-32.3: approved participation and current standings for an authorized manager."""
            members, standings = scoring.participation(x_staff_key)
            return {"members": members, "standings": standings}

        @router.post("/registrations/sync", response_model=SyncView)
        def sync():
            """AC-32.4: pull new registrations now (the service also does this every few seconds)."""
            return {"added": scoring.sync_registrations()}


store = SqlScoringStore(DatabaseSettings.from_environment())
members_url = os.environ.get("MEMBER_URL", CONFIG["dependencies"]["IMemberProfile"])
service = ScoringService(store, HttpRegistrationFeed.from_file(members_url, os.environ.get("MEMBER_FEED_KEY_FILE")),
                         HttpStaffCheck(members_url))
SYNC_SECONDS = float(os.environ.get("SCORING_REGISTRATION_SYNC_SECONDS", "3"))


async def follow_registrations():
    while True:
        try:
            await asyncio.to_thread(service.sync_registrations)
        except Exception:                   # Member Management may be restarting; try again next round
            log.warning("Registration sync failed; retrying", exc_info=True)
        await asyncio.sleep(SYNC_SECONDS)


@asynccontextmanager
async def lifespan(_app):
    task = asyncio.create_task(follow_registrations()) if service.feed is not None else None
    yield
    if task is not None:
        task.cancel()


app = create_app(CONFIG, lifespan=lifespan)
app.include_router(ScoringApi(service).router)


@app.exception_handler(NotAuthorized)
async def not_authorized(_request, _error):
    return JSONResponse(status_code=403, content={"detail": "The participation overview needs authorized manager access."})


@app.exception_handler(MembersUnavailable)
async def members_unavailable(_request, _error):
    return JSONResponse(status_code=503, content={"detail": "Member Management did not answer; please retry."})


@app.exception_handler(OutcomeConflict)
async def outcome_conflict(_request, _error):
    return JSONResponse(status_code=409, content={"detail": "This session was already scored with a different outcome; the recorded result is kept."})


@app.exception_handler(UnknownSession)
async def unknown_session(_request, _error):
    return JSONResponse(status_code=404, content={"detail": "No outcome has been scored for this session."})


@app.exception_handler(ValueError)
async def invalid_outcome(_request, error):
    return JSONResponse(status_code=422, content={"detail": str(error)})


@app.exception_handler(psycopg.Error)
async def unavailable_database(_request, _error):
    return JSONResponse(status_code=503, content={"detail": "Scores are temporarily unavailable; please retry."})


web_root = Path(os.environ.get("GYMARENA_SCORING_WEB_ROOT", "/app/web"))
if web_root.is_dir():
    app.mount("/console", StaticFiles(directory=web_root, html=True), name="console")
