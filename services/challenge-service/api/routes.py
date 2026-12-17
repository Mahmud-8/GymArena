"""IChallenge slice: trainer assessment and the next approved, adapted challenge (US-27)."""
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
from pydantic import BaseModel, ConfigDict, Field

from gymarena_runtime import create_app
from gymarena_runtime.app import DatabaseSettings
from application.challenges import ChallengeService
from domain.models import NoApprovedLevel, NoApprovedRule
from infrastructure.clients import HttpApprovedHistory, ScoringUnavailable
from infrastructure.repository import SqlChallengeStore

CONFIG = {
    "folder": "challenge-service", "name": "Challenge Management", "interface": "IChallenge",
    "requirements": "FR-13, FR-14",
    "tables": ["assessments", "level_approvals", "current_levels", "challenge_rule_versions", "challenge_assignments"],
    "views": [], "dependencies": {"IMemberProfile": "http://member-service:8000", "IScoring": "http://scoring-service:8000"},
    "external_interfaces": [],
    "implemented_operations": ["rules", "assess", "next_challenge"],
}

Exercise = Literal["SQUAT", "JUMPING_JACK"]


class AssessmentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    exercise: Exercise
    observed_repetitions: int = Field(ge=0)
    active_ms: int = Field(gt=0)
    trainer_id: UUID
    approved_level: int = Field(gt=0)


class NextBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    exercise: Exercise


class RuleView(BaseModel):
    rule_version_id: UUID
    exercise: str
    level: int
    target_repetitions: int
    active_limit_ms: int
    reward_points: int
    timeout_deduction: int
    winner_rule: str


class ApprovalView(BaseModel):
    approval_id: UUID
    member_id: UUID
    exercise: str
    approved_level: int
    approved_at: datetime


class AssignmentView(BaseModel):
    assignment_id: UUID
    member_id: UUID
    rule: RuleView
    approved_level: int
    adaptation: str
    reason: str
    assigned_at: datetime | None


class ChallengeApi:
    def __init__(self, challenges: ChallengeService):
        self.router = router = APIRouter(prefix="/api/challenges", tags=["challenges"])

        @router.get("/rules", response_model=list[RuleView])
        def rules(exercise: Exercise):
            return challenges.rules(exercise)

        @router.post("/members/{member_id}/assessments", response_model=ApprovalView, status_code=201)
        def assess(member_id: UUID, body: AssessmentBody):
            return challenges.assess(member_id, body.exercise, body.observed_repetitions, body.active_ms,
                                     body.trainer_id, body.approved_level)

        @router.post("/members/{member_id}/next", response_model=AssignmentView)
        def next_challenge(member_id: UUID, body: NextBody):
            assignment = challenges.next_challenge(member_id, body.exercise)
            approval = challenges.store.current_approval(member_id, body.exercise)
            return {"assignment_id": assignment.assignment_id, "member_id": member_id, "rule": assignment.rule,
                    "approved_level": approval.approved_level, "adaptation": assignment.adaptation.direction,
                    "reason": assignment.adaptation.reason, "assigned_at": assignment.assigned_at}


store = SqlChallengeStore(DatabaseSettings.from_environment())
service = ChallengeService(store, HttpApprovedHistory(os.environ.get("SCORING_URL", CONFIG["dependencies"]["IScoring"])))


@asynccontextmanager
async def lifespan(_app):
    store.migrate()
    yield


app = create_app(CONFIG, lifespan=lifespan)
app.include_router(ChallengeApi(service).router)

ERRORS = {
    NoApprovedLevel: (409, "A trainer has not approved a level for this member and exercise yet."),
    NoApprovedRule: (422, "No trainer-approved rules exist for that level."),
    ScoringUnavailable: (503, "Score Management did not answer; no challenge was assigned. Please retry."),
}
for error_type, (code, detail) in ERRORS.items():
    def handler(_request, _error, code=code, detail=detail):
        return JSONResponse(status_code=code, content={"detail": detail})
    app.add_exception_handler(error_type, handler)


@app.exception_handler(psycopg.Error)
async def unavailable_database(_request, _error):
    return JSONResponse(status_code=503, content={"detail": "Challenge data is temporarily unavailable; please retry."})


web_root = Path(os.environ.get("GYMARENA_CHALLENGE_WEB_ROOT", "/app/web"))
if web_root.is_dir():
    app.mount("/console", StaticFiles(directory=web_root, html=True), name="console")
