"""INotifications slice: renewal reminders (US-14) and approved-activity follow-up (US-16)."""
import os
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from uuid import UUID

import psycopg
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from gymarena_runtime import create_app
from gymarena_runtime.app import DatabaseSettings
from application.notifications import NotificationService
from domain.models import DependencyUnavailable, FollowUpKind, RenewalEvent, UnknownMembership
from infrastructure.clients import HttpApprovedActivityReader, HttpMembershipReader, LoggingWhatsAppGateway
from infrastructure.repository import SqlNotificationStore

CONFIG = {
    "folder": "notification-service", "name": "Notification Management", "interface": "INotifications",
    "requirements": "FR-07, FR-08",
    "tables": ["reminder_settings", "reminder_offsets", "reminder_jobs", "message_records", "delivery_attempts",
               "message_status_events", "renewal_cursors"],
    "views": [], "dependencies": {"IScoring": "http://scoring-service:8000", "IMembership": "http://membership-service:8000"},
    "external_interfaces": ["IWhatsAppGateway"],
    "implemented_operations": ["schedule", "jobs", "apply_renewal", "sync_renewals", "release_due",
                               "follow_up_status", "send_follow_up", "messages"],
}


class RenewalEventBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sequence: int = Field(ge=1)
    member_id: UUID
    previous_expiry: date
    revised_expiry: date


class ReleaseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: datetime | None = Field(default=None, description="Run the worker as of this time (demo and tests).")


class FollowUpBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: FollowUpKind


class JobView(BaseModel):
    job_id: UUID
    expected_expiry: date
    offset_days: int
    due_at: datetime
    status: str


class RenewalResult(BaseModel):
    applied: bool
    cancelled: int
    scheduled: int


class SyncView(BaseModel):
    processed: int
    ignored: int
    cancelled: int
    scheduled: int
    cursor: int


class ReleaseView(BaseModel):
    sent: list[UUID]
    suppressed: list[UUID]
    failed: list[UUID]
    deferred: list[UUID]


class MessageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    message_id: UUID
    member_id: UUID
    kind: str
    recipient: str
    body: str
    selection_reason: str
    status: str
    job_id: UUID | None
    provider_message_id: str | None
    created_at: datetime | None


class SummaryView(BaseModel):
    approved_sessions: int
    total_points: int
    wins: int
    last_session_at: datetime


class StatusView(BaseModel):
    member_id: UUID
    status: str
    detail: str
    summary: SummaryView | None


class FollowUpView(BaseModel):
    status: str
    detail: str
    message: MessageView | None


def job_view(job) -> dict:
    return {"job_id": job.job_id, "expected_expiry": job.expected_expiry, "offset_days": job.offset_days,
            "due_at": job.due_at, "status": job.status.value}


class NotificationApi:
    def __init__(self, notifications: NotificationService):
        self.router = router = APIRouter(prefix="/api/notifications", tags=["notifications"])

        @router.post("/reminders/{member_id}", response_model=list[JobView])
        def schedule(member_id: UUID):
            return [job_view(j) for j in notifications.schedule(member_id)]

        @router.get("/reminders/{member_id}", response_model=list[JobView])
        def jobs(member_id: UUID):
            return [job_view(j) for j in notifications.jobs(member_id)]

        @router.post("/renewal-events", response_model=RenewalResult)
        def renewal_event(body: RenewalEventBody):
            applied, cancelled, scheduled = notifications.apply_renewal(RenewalEvent(
                body.sequence, body.member_id, body.previous_expiry, body.revised_expiry))
            return {"applied": applied, "cancelled": cancelled, "scheduled": scheduled}

        @router.post("/renewal-feed/sync", response_model=SyncView)
        def sync():
            return notifications.sync_renewals()

        @router.post("/reminder-runs", response_model=ReleaseView)
        def release(body: ReleaseBody):
            return notifications.release_due(body.as_of)

        @router.get("/members/{member_id}/follow-up-status", response_model=StatusView)
        def follow_up_status(member_id: UUID):
            status, summary = notifications.follow_up_status(member_id)
            detail = ("Approved activity is available for follow-up." if summary else
                      "No recorded camera session for this member. This does not mean the member was absent from the gym.")
            return {"member_id": member_id, "status": status, "detail": detail, "summary": summary}

        @router.post("/members/{member_id}/follow-ups", response_model=FollowUpView)
        def follow_up(member_id: UUID, body: FollowUpBody):
            return notifications.send_follow_up(member_id, body.kind)

        @router.get("/members/{member_id}/messages", response_model=list[MessageView])
        def messages(member_id: UUID):
            return notifications.messages(member_id)


store = SqlNotificationStore(DatabaseSettings.from_environment())
deps = CONFIG["dependencies"]
service = NotificationService(
    store, HttpMembershipReader(os.environ.get("MEMBERSHIP_URL", deps["IMembership"])),
    HttpApprovedActivityReader(os.environ.get("SCORING_URL", deps["IScoring"])), LoggingWhatsAppGateway())


@asynccontextmanager
async def lifespan(_app):
    store.migrate()
    yield


app = create_app(CONFIG, lifespan=lifespan)
app.include_router(NotificationApi(service).router)


@app.exception_handler(UnknownMembership)
async def unknown_membership(_request, _error):
    return JSONResponse(status_code=404, content={"detail": "Membership Management has no membership for this member."})


@app.exception_handler(DependencyUnavailable)
async def dependency_unavailable(_request, _error):
    return JSONResponse(status_code=503, content={"detail": "A required GymArena service did not answer; nothing was sent. Please retry."})


@app.exception_handler(psycopg.Error)
async def unavailable_database(_request, _error):
    return JSONResponse(status_code=503, content={"detail": "Notification data is temporarily unavailable; please retry."})


web_root = Path(os.environ.get("GYMARENA_NOTIFICATION_WEB_ROOT", "/app/web"))
if web_root.is_dir():
    app.mount("/console", StaticFiles(directory=web_root, html=True), name="console")
