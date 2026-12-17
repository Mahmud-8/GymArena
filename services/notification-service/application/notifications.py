"""INotifications use cases: renewal reminders (US-14) and approved-activity follow-up (US-16)."""
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Callable, Protocol
from uuid import UUID, uuid4

from domain.models import (
    NO_RECORDED_SESSION, NO_RECORDED_SESSION_TEXT, ApprovedSummary, CurrentMembership, DependencyUnavailable,
    FollowUpKind, JobStatus, MessageRecord, MessageSendFailed, ReminderJob, ReminderSettings, RenewalEvent,
    UnknownMembership, follow_up_text, reminder_text,
)


class INotificationStore(Protocol):
    def settings(self) -> ReminderSettings: ...
    def schedule(self, member_id: UUID, expiry: date, settings: ReminderSettings) -> list[ReminderJob]: ...
    def apply_renewal(self, event: RenewalEvent, settings: ReminderSettings) -> tuple[bool, int, int]: ...
    def cursor(self) -> int: ...
    def claim_due(self, as_of: datetime, limit: int) -> list[ReminderJob]: ...
    def finish(self, job_id: UUID, status: JobStatus) -> None: ...
    def record_reminder(self, job: ReminderJob, message: MessageRecord) -> None: ...
    def jobs(self, member_id: UUID) -> list[ReminderJob]: ...
    def message_by_dedupe(self, dedupe_key: str) -> MessageRecord | None: ...
    def record_message(self, message: MessageRecord, dedupe_key: str) -> None: ...
    def messages(self, member_id: UUID) -> list[MessageRecord]: ...


class IMembershipReader(Protocol):
    def current(self, member_id: UUID) -> CurrentMembership | None: ...
    def renewals(self, after: int, limit: int) -> list[RenewalEvent]: ...


class IApprovedActivityReader(Protocol):
    def approved_summary(self, member_id: UUID) -> ApprovedSummary | None: ...


class IWhatsAppGateway(Protocol):
    def send(self, number: str, text: str) -> str: ...


@dataclass
class ReleaseReport:
    sent: list[UUID] = field(default_factory=list)
    suppressed: list[UUID] = field(default_factory=list)
    failed: list[UUID] = field(default_factory=list)
    deferred: list[UUID] = field(default_factory=list)


@dataclass(frozen=True)
class SyncReport:
    processed: int
    ignored: int
    cancelled: int
    scheduled: int
    cursor: int


@dataclass(frozen=True)
class FollowUpResult:
    status: str
    detail: str
    message: MessageRecord | None = None
    created: bool = False


class NotificationService:
    def __init__(self, store: INotificationStore, membership: IMembershipReader,
                 activity: IApprovedActivityReader, gateway: IWhatsAppGateway,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.store, self.membership, self.activity, self.gateway, self.now = store, membership, activity, gateway, now

    # --- FR-07 renewal reminders -------------------------------------------------------------

    def schedule(self, member_id: UUID) -> list[ReminderJob]:
        """One pending reminder per enabled offset for the member's current expiry; repeats add none."""
        current = self.membership.current(member_id)
        if current is None:
            raise UnknownMembership
        self.store.schedule(member_id, current.expiry_date, self.store.settings())
        return self.store.jobs(member_id)

    def apply_renewal(self, event: RenewalEvent) -> tuple[bool, int, int]:
        """AC-14.1 cancels pending reminders of the old expiry; AC-14.2 a repeated event changes nothing."""
        return self.store.apply_renewal(event, self.store.settings())

    def sync_renewals(self, limit: int = 100) -> SyncReport:
        """Read the Membership renewal feed after the stored cursor and apply each event once."""
        events = self.membership.renewals(self.store.cursor(), limit)
        processed = ignored = cancelled = scheduled = 0
        for event in events:
            applied, cancelled_now, scheduled_now = self.apply_renewal(event)
            processed += applied
            ignored += not applied
            cancelled += cancelled_now
            scheduled += scheduled_now
        return SyncReport(processed, ignored, cancelled, scheduled, self.store.cursor())

    def release_due(self, as_of: datetime | None = None, limit: int = 50) -> ReleaseReport:
        """AC-14.3: every due reminder is rechecked against the current expiry before it is sent."""
        report = ReleaseReport()
        for job in self.store.claim_due(as_of or self.now(), limit):
            try:
                current = self.membership.current(job.member_id)
            except DependencyUnavailable:
                self.store.finish(job.job_id, JobStatus.PENDING)          # retry later; nothing sent
                report.deferred.append(job.job_id)
                continue
            if current is None or current.expiry_date != job.expected_expiry:
                self.store.finish(job.job_id, JobStatus.CANCELLED)
                report.suppressed.append(job.job_id)
                continue
            message = self._send(job.member_id, current.whatsapp_number, "RENEWAL", reminder_text(job.expected_expiry),
                                 f"reminder {job.offset_days} days before {job.expected_expiry.isoformat()}", job.job_id)
            self.store.record_reminder(job, message)
            (report.sent if message.status == "ACCEPTED" else report.failed).append(job.job_id)
        return report

    def jobs(self, member_id: UUID) -> list[ReminderJob]:
        return self.store.jobs(member_id)

    # --- FR-08 follow-up ---------------------------------------------------------------------

    def follow_up_status(self, member_id: UUID) -> tuple[str, ApprovedSummary | None]:
        """AC-16.2: without an approved camera-session record the status never claims absence."""
        summary = self.activity.approved_summary(member_id)
        return ("APPROVED_ACTIVITY", summary) if summary else (NO_RECORDED_SESSION, None)

    def send_follow_up(self, member_id: UUID, kind: FollowUpKind) -> FollowUpResult:
        """AC-16.1: send the summary or invitation built from approved activity, once per result."""
        summary = self.activity.approved_summary(member_id)
        if summary is None:
            return FollowUpResult(NO_RECORDED_SESSION, NO_RECORDED_SESSION_TEXT)
        dedupe = f"followup:{member_id}:{kind.value}:{summary.last_result_id}"
        existing = self.store.message_by_dedupe(dedupe)
        if existing:
            return FollowUpResult("ALREADY_SENT", "This follow-up was already sent for the latest approved result.",
                                  existing)
        current = self.membership.current(member_id)
        if current is None:
            raise UnknownMembership
        message = self._send(member_id, current.whatsapp_number,
                             "ACTIVITY" if kind is FollowUpKind.SUMMARY else "INVITATION",
                             follow_up_text(kind, summary), f"approved result {summary.last_result_id}")
        self.store.record_message(message, dedupe)
        return FollowUpResult(message.status, "Follow-up recorded in the member's message history.", message, True)

    def messages(self, member_id: UUID) -> list[MessageRecord]:
        return self.store.messages(member_id)

    def _send(self, member_id, number, kind, body, reason, job_id=None) -> MessageRecord:
        try:
            provider_id, status = self.gateway.send(number, body), "ACCEPTED"
        except MessageSendFailed:
            provider_id, status = None, "FAILED"
        return MessageRecord(uuid4(), member_id, kind, number, body, reason, status, job_id, provider_id)
