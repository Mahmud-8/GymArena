"""IScoring slice: score finalized outcomes once with valid winners (US-30) and report approved activity."""
import os
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Query, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import Counter
from pydantic import BaseModel, ConfigDict, Field

from gymarena_runtime import create_app
from gymarena_runtime.app import DatabaseSettings
from application.scoring import ScoringService
from domain.models import OutcomeConflict, ParticipantResult, SessionOutcome, UnknownSession
from infrastructure.repository import SqlScoringStore

CONFIG = {
    "folder": "scoring-service", "name": "Score Management", "interface": "IScoring", "requirements": "FR-15, FR-16",
    "tables": ["member_scores", "processed_sessions", "score_entries", "leaderboard_state", "leaderboard_outbox",
               "leaderboard_outbox_members", "registration_cursors"],
    "views": ["overall_leaderboard", "comparable_leaderboard"],
    "dependencies": {"IMemberProfile": "http://member-service:8000", "ISessionControl": "http://session-service:8000"},
    "external_interfaces": [],
    "implemented_operations": ["record_outcome", "result", "approved_summary", "history", "leaderboard"],
}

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


store = SqlScoringStore(DatabaseSettings.from_environment())
app = create_app(CONFIG)
app.include_router(ScoringApi(ScoringService(store)).router)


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
