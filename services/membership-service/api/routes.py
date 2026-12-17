"""IMembership slice: record memberships, renew them, and publish the ordered renewal feed."""
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Query, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from gymarena_runtime import create_app
from gymarena_runtime.app import DatabaseSettings
from application.memberships import MembershipService
from domain.models import (
    Membership, MembershipConflict, MembershipNotFound, Renewal, RenewalConflict, StaleRenewal,
)
from infrastructure.repository import SqlMembershipStore

CONFIG = {
    "folder": "membership-service", "name": "Membership Management", "interface": "IMembership",
    "requirements": "FR-03, FR-04",
    "tables": ["memberships", "renewal_records", "renewal_outbox", "renewal_feed_state"],
    "views": [], "dependencies": {"IMemberProfile": "http://member-service:8000"}, "external_interfaces": [],
    "implemented_operations": ["record", "current", "renew", "renewals"],
}


class MembershipBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    member_id: UUID
    start_date: date
    expiry_date: date
    whatsapp_number: str = Field(min_length=8, max_length=24)


class RenewalBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    renewal_id: UUID
    previous_expiry: date
    revised_expiry: date
    recorded_by: UUID


class MembershipView(BaseModel):
    member_id: UUID
    start_date: date
    expiry_date: date
    whatsapp_number: str
    status: str
    version: int


class RenewalEventView(BaseModel):
    sequence: int
    event_id: UUID
    renewal_id: UUID
    member_id: UUID
    previous_expiry: date
    revised_expiry: date


class RenewalView(BaseModel):
    membership: MembershipView
    event: RenewalEventView


class FeedView(BaseModel):
    events: list[RenewalEventView]
    next_cursor: int
    has_more: bool


def view(membership: Membership) -> dict:
    today = datetime.now(timezone.utc).date()
    return {"member_id": membership.member_id, "start_date": membership.start_date,
            "expiry_date": membership.expiry_date, "whatsapp_number": membership.whatsapp_number,
            "status": membership.status(today), "version": membership.version}


class MembershipApi:
    def __init__(self, memberships: MembershipService):
        self.router = router = APIRouter(prefix="/api", tags=["memberships"])

        @router.post("/memberships", response_model=MembershipView, status_code=201)
        def record(body: MembershipBody, response: Response):
            stored, created = memberships.record(Membership(
                body.member_id, body.start_date, body.expiry_date, body.whatsapp_number))
            if not created:
                response.status_code = 200
            return view(stored)

        @router.get("/memberships/{member_id}", response_model=MembershipView)
        def current(member_id: UUID):
            return view(memberships.current(member_id))

        @router.post("/memberships/{member_id}/renewals", response_model=RenewalView, status_code=201)
        def renew(member_id: UUID, body: RenewalBody, response: Response):
            membership, event, created = memberships.renew(Renewal(
                body.renewal_id, member_id, body.previous_expiry, body.revised_expiry, body.recorded_by))
            if not created:
                response.status_code = 200
            return {"membership": view(membership), "event": event}

        @router.get("/membership-renewals", response_model=FeedView)
        def renewals(after: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=200)] = 100):
            batch = memberships.renewals(after, limit + 1)
            events = batch[:limit]
            return {"events": events, "next_cursor": events[-1].sequence if events else after,
                    "has_more": len(batch) > limit}


store = SqlMembershipStore(DatabaseSettings.from_environment())
app = create_app(CONFIG)
app.include_router(MembershipApi(MembershipService(store)).router)

ERRORS = {
    MembershipNotFound: (404, "No membership is recorded for this member."),
    MembershipConflict: (409, "A membership with different terms is already recorded for this member."),
    StaleRenewal: (409, "The expiry date changed since this renewal was prepared. Reload the membership and retry."),
    RenewalConflict: (409, "This renewal ID was already used for different dates."),
}

for error_type, (status, detail) in ERRORS.items():
    def handler(_request, _error, status=status, detail=detail):
        return JSONResponse(status_code=status, content={"detail": detail})
    app.add_exception_handler(error_type, handler)


@app.exception_handler(ValueError)
async def invalid_terms(_request, error):
    return JSONResponse(status_code=422, content={"detail": str(error)})


@app.exception_handler(psycopg.Error)
async def unavailable_database(_request, _error):
    return JSONResponse(status_code=503, content={"detail": "Membership data is temporarily unavailable; please retry."})


web_root = Path(os.environ.get("GYMARENA_MEMBERSHIP_WEB_ROOT", "/app/web"))
if web_root.is_dir():
    app.mount("/console", StaticFiles(directory=web_root, html=True), name="console")
