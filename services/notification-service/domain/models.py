"""Renewal reminders and activity follow-up (FR-07, FR-08), independent of HTTP and PostgreSQL.

The rules match the Java domain model (com.gymarena.notification): one reminder per
(member, expiry, offset, channel), renewals cancel pending reminders of the old expiry, and a
due reminder is released only when the member's current expiry still equals its expiry.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import Enum
from uuid import UUID
from zoneinfo import ZoneInfo

CHANNEL = "WHATSAPP"


class JobStatus(str, Enum):
    PENDING = "PENDING"
    CLAIMED = "CLAIMED"
    RELEASED = "RELEASED"
    CANCELLED = "CANCELLED"
    ACCEPTED = "ACCEPTED"
    FAILED = "FAILED"


class FollowUpKind(str, Enum):
    SUMMARY = "SUMMARY"
    INVITATION = "INVITATION"


NO_RECORDED_SESSION = "NO_RECORDED_CAMERA_SESSION"
NO_RECORDED_SESSION_TEXT = ("No recorded camera session for this member. "
                            "This does not mean the member was absent from the gym.")


@dataclass(frozen=True)
class ReminderSettings:
    gym_timezone: str
    send_time: time
    offsets: dict[int, UUID]            # offset days -> reminder_offsets.offset_id (enabled only)

    def due_at(self, expiry: date, offset_days: int) -> datetime:
        local = datetime.combine(expiry - timedelta(days=offset_days), self.send_time, ZoneInfo(self.gym_timezone))
        return local.astimezone(ZoneInfo("UTC"))


@dataclass(frozen=True)
class ReminderJob:
    job_id: UUID
    member_id: UUID
    expected_expiry: date
    offset_days: int
    due_at: datetime
    status: JobStatus = JobStatus.PENDING


@dataclass(frozen=True)
class RenewalEvent:
    sequence: int
    member_id: UUID
    previous_expiry: date
    revised_expiry: date


@dataclass(frozen=True)
class CurrentMembership:
    member_id: UUID
    expiry_date: date
    whatsapp_number: str


@dataclass(frozen=True)
class ApprovedSummary:
    """Approved activity from Score Management: only finalized, approved challenge results."""
    member_id: UUID
    approved_sessions: int
    total_points: int
    wins: int
    last_result_id: UUID
    last_session_at: datetime


@dataclass(frozen=True)
class MessageRecord:
    message_id: UUID
    member_id: UUID
    kind: str
    recipient: str
    body: str
    selection_reason: str
    status: str
    job_id: UUID | None = None
    provider_message_id: str | None = None
    created_at: datetime | None = None


def reminder_text(expiry: date) -> str:
    return f"Your GymArena membership expires on {expiry.isoformat()}. Renew at the front desk to keep training."


def follow_up_text(kind: FollowUpKind, summary: ApprovedSummary) -> str:
    if kind is FollowUpKind.SUMMARY:
        return (f"Your GymArena summary: {summary.approved_sessions} approved challenge sessions, "
                f"{summary.wins} wins and {summary.total_points} points. Keep it up!")
    return (f"You have {summary.total_points} GymArena points from {summary.approved_sessions} approved sessions. "
            "Your next challenge is ready at the kiosk. Come and beat your score!")


class UnknownMembership(Exception):
    """Membership Management has no membership for this member."""


class DependencyUnavailable(Exception):
    """A service this operation needs did not answer, so nothing was changed or sent."""


class MessageSendFailed(Exception):
    """The WhatsApp gateway refused the message."""
