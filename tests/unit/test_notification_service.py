"""Unit tests for the notification slice: obsolete reminders (US-14) and follow-up (US-16).

Every test carries its test-case ID (TC-NTS-<n>) in its name, continuing the
TC-NTS-01..09 contract tests. Fakes stand in for PostgreSQL, Membership and Score
Management and the WhatsApp gateway; SQL adapter tests use a scripted cursor.
"""
from __future__ import annotations

import io
import json
import urllib.error
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID, uuid4

import psycopg
import pytest

from conftest import _load_service_module

MODULE = _load_service_module("notification-service")

from application.notifications import NotificationService  # noqa: E402
from domain.models import (  # noqa: E402
    NO_RECORDED_SESSION, ApprovedSummary, CurrentMembership, DependencyUnavailable, FollowUpKind, JobStatus,
    MessageRecord, MessageSendFailed, ReminderJob, ReminderSettings, RenewalEvent, UnknownMembership,
)
from infrastructure import clients  # noqa: E402
from infrastructure.clients import (  # noqa: E402
    HttpApprovedActivityReader, HttpMembershipReader, LoggingWhatsAppGateway, get_json,
)
from infrastructure.repository import SqlNotificationStore  # noqa: E402

SETTINGS = ReminderSettings("Africa/Cairo", time(10, 0), {7: uuid4(), 3: uuid4(), 1: uuid4()})
EXPIRY = date(2026, 12, 24)
RENEWED = date(2027, 1, 23)


class MemoryStore:
    """In-memory INotificationStore with the same rules as SqlNotificationStore."""

    def __init__(self):
        self.jobs_by_id, self.cursor_value, self.messages_by_key = {}, 0, {}

    def settings(self):
        return SETTINGS

    def _schedule(self, member_id, expiry, settings):
        keys = {(j.member_id, j.expected_expiry, j.offset_days) for j in self.jobs_by_id.values()}
        created = 0
        for days in settings.offsets:
            if (member_id, expiry, days) not in keys:
                job = ReminderJob(uuid4(), member_id, expiry, days, settings.due_at(expiry, days))
                self.jobs_by_id[job.job_id] = job
                created += 1
        return created

    def schedule(self, member_id, expiry, settings):
        self._schedule(member_id, expiry, settings)
        return self.jobs(member_id)

    def apply_renewal(self, event, settings):
        if event.sequence <= self.cursor_value:
            return False, 0, 0
        cancelled = 0
        for job in list(self.jobs_by_id.values()):
            if (job.member_id, job.expected_expiry) == (event.member_id, event.previous_expiry) and \
                    job.status in (JobStatus.PENDING, JobStatus.CLAIMED):
                self.jobs_by_id[job.job_id] = replace(job, status=JobStatus.CANCELLED)
                cancelled += 1
        scheduled = self._schedule(event.member_id, event.revised_expiry, settings)
        self.cursor_value = event.sequence
        return True, cancelled, scheduled

    def cursor(self):
        return self.cursor_value

    def claim_due(self, as_of, limit):
        due = sorted((j for j in self.jobs_by_id.values() if j.status is JobStatus.PENDING and j.due_at <= as_of),
                     key=lambda j: j.due_at)[:limit]
        for job in due:
            self.jobs_by_id[job.job_id] = replace(job, status=JobStatus.CLAIMED)
        return due

    def finish(self, job_id, status):
        self.jobs_by_id[job_id] = replace(self.jobs_by_id[job_id], status=status)

    def record_reminder(self, job, message):
        self.messages_by_key[f"reminder:{job.job_id}"] = message
        self.finish(job.job_id, JobStatus.ACCEPTED if message.status == "ACCEPTED" else JobStatus.FAILED)

    def jobs(self, member_id):
        return sorted((j for j in self.jobs_by_id.values() if j.member_id == member_id),
                      key=lambda j: (j.expected_expiry, -j.offset_days))

    def message_by_dedupe(self, key):
        return self.messages_by_key.get(key)

    def record_message(self, message, key):
        self.messages_by_key[key] = message

    def messages(self, member_id):
        return [m for m in self.messages_by_key.values() if m.member_id == member_id]


class FakeMembership:
    def __init__(self):
        self.expiry, self.events, self.down = {}, [], False

    def current(self, member_id):
        if self.down:
            raise DependencyUnavailable
        expiry = self.expiry.get(member_id)
        return CurrentMembership(member_id, expiry, "+201001234567") if expiry else None

    def renewals(self, after, limit):
        return [e for e in self.events if e.sequence > after][:limit]

    def renew(self, member_id, revised):
        event = RenewalEvent(len(self.events) + 1, member_id, self.expiry[member_id], revised)
        self.expiry[member_id] = revised
        self.events.append(event)
        return event


class FakeActivity:
    def __init__(self):
        self.summaries = {}

    def approved_summary(self, member_id):
        return self.summaries.get(member_id)


class FakeGateway:
    def __init__(self):
        self.sent, self.refuse = [], False

    def send(self, number, text):
        if self.refuse:
            raise MessageSendFailed
        self.sent.append((number, text))
        return f"wamid.test-{len(self.sent)}"


@pytest.fixture
def world():
    store, membership, activity, gateway = MemoryStore(), FakeMembership(), FakeActivity(), FakeGateway()
    service = NotificationService(store, membership, activity, gateway)
    member = uuid4()
    membership.expiry[member] = EXPIRY
    return service, store, membership, activity, gateway, member


def at(day: date, hour=12):
    return datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc)


# --- US-14 -----------------------------------------------------------------------------------

def test_TC_NTS_10_reminders_are_scheduled_once_per_offset_at_gym_send_time(world):
    service, store, *_ , member = world
    jobs = service.schedule(member)
    assert [j.offset_days for j in jobs] == [7, 3, 1] and all(j.status is JobStatus.PENDING for j in jobs)
    assert jobs[0].due_at == datetime(2026, 12, 17, 8, 0, tzinfo=timezone.utc)     # 10:00 Cairo = 08:00 UTC
    assert len(service.schedule(member)) == 3
    with pytest.raises(UnknownMembership):
        service.schedule(uuid4())


def test_TC_NTS_11_a_renewal_cancels_pending_reminders_of_the_old_expiry(world):
    """AC-14.1"""
    service, store, membership, *_, member = world
    service.schedule(member)
    applied, cancelled, scheduled = service.apply_renewal(membership.renew(member, RENEWED))
    assert (applied, cancelled, scheduled) == (True, 3, 3)
    by_expiry = {(j.expected_expiry, j.status) for j in service.jobs(member)}
    assert by_expiry == {(EXPIRY, JobStatus.CANCELLED), (RENEWED, JobStatus.PENDING)}


def test_TC_NTS_12_a_repeated_renewal_event_does_not_recreate_cancelled_reminders(world):
    """AC-14.2"""
    service, store, membership, *_, member = world
    service.schedule(member)
    event = membership.renew(member, RENEWED)
    service.apply_renewal(event)
    assert service.apply_renewal(event) == (False, 0, 0)
    report = service.sync_renewals()
    assert (report.processed, report.ignored, report.cursor) == (0, 0, 1)
    assert sum(j.status is JobStatus.PENDING for j in service.jobs(member)) == 3
    assert sum(j.status is JobStatus.CANCELLED for j in service.jobs(member)) == 3


def test_TC_NTS_13_the_feed_sync_applies_each_event_once(world):
    service, store, membership, *_, member = world
    service.schedule(member)
    membership.renew(member, RENEWED)
    first = service.sync_renewals()
    assert (first.processed, first.cancelled, first.scheduled, first.cursor) == (1, 3, 3, 1)
    again = service.sync_renewals()
    assert (again.processed, again.cancelled) == (0, 0)


def test_TC_NTS_14_a_due_reminder_with_a_changed_expiry_is_suppressed_even_if_the_event_is_late(world):
    """AC-14.3"""
    service, store, membership, _, gateway, member = world
    service.schedule(member)
    membership.renew(member, RENEWED)               # the renewal event has not been read yet
    report = service.release_due(at(EXPIRY - timedelta(days=3)))
    assert len(report.suppressed) == 2 and report.sent == [] and gateway.sent == []
    assert [j.status for j in service.jobs(member) if j.expected_expiry == EXPIRY] == [
        JobStatus.CANCELLED, JobStatus.CANCELLED, JobStatus.PENDING]


def test_TC_NTS_15_a_due_reminder_with_the_current_expiry_is_sent_once(world):
    service, store, membership, _, gateway, member = world
    service.schedule(member)
    report = service.release_due(at(EXPIRY - timedelta(days=7)))
    assert len(report.sent) == 1 and "2026-12-24" in gateway.sent[0][1]
    assert service.release_due(at(EXPIRY - timedelta(days=7))).sent == []
    message = service.messages(member)[0]
    assert message.kind == "RENEWAL" and message.job_id == report.sent[0] and message.status == "ACCEPTED"


def test_TC_NTS_16_an_unreachable_membership_service_defers_and_a_refused_send_fails(world):
    service, store, membership, _, gateway, member = world
    service.schedule(member)
    membership.down = True
    report = service.release_due(at(EXPIRY - timedelta(days=7)))
    assert len(report.deferred) == 1 and gateway.sent == []
    assert service.jobs(member)[0].status is JobStatus.PENDING
    membership.down, gateway.refuse = False, True
    report = service.release_due(at(EXPIRY - timedelta(days=7)))
    assert len(report.failed) == 1 and service.jobs(member)[0].status is JobStatus.FAILED
    assert service.release_due() is not None       # default clock is the current UTC time


# --- US-16 -----------------------------------------------------------------------------------

def summary(member, sessions=3):
    return ApprovedSummary(member, sessions, 120, 2, uuid4(), datetime(2026, 12, 20, 18, tzinfo=timezone.utc))


def test_TC_NTS_17_follow_up_sends_the_approved_summary_and_records_the_member_link(world):
    """AC-16.1"""
    service, store, membership, activity, gateway, member = world
    activity.summaries[member] = summary(member)
    assert service.follow_up_status(member)[0] == "APPROVED_ACTIVITY"
    result = service.send_follow_up(member, FollowUpKind.SUMMARY)
    assert result.status == "ACCEPTED" and result.created and "3 approved challenge sessions" in gateway.sent[0][1]
    history = service.messages(member)
    assert history[0].member_id == member and history[0].kind == "ACTIVITY"
    invitation = service.send_follow_up(member, FollowUpKind.INVITATION)
    assert invitation.message.kind == "INVITATION" and "next challenge" in invitation.message.body


def test_TC_NTS_18_the_same_follow_up_is_not_sent_twice_for_one_result(world):
    service, store, membership, activity, gateway, member = world
    activity.summaries[member] = summary(member)
    service.send_follow_up(member, FollowUpKind.SUMMARY)
    again = service.send_follow_up(member, FollowUpKind.SUMMARY)
    assert again.status == "ALREADY_SENT" and len(gateway.sent) == 1


def test_TC_NTS_19_without_an_approved_session_the_status_never_claims_absence(world):
    """AC-16.2"""
    service, store, membership, activity, gateway, member = world
    status, found = service.follow_up_status(member)
    assert status == NO_RECORDED_SESSION and found is None
    result = service.send_follow_up(member, FollowUpKind.SUMMARY)
    assert result.status == NO_RECORDED_SESSION and "does not mean the member was absent" in result.detail
    assert gateway.sent == [] and service.messages(member) == []
    stranger = uuid4()
    activity.summaries[stranger] = summary(stranger)
    with pytest.raises(UnknownMembership):
        service.send_follow_up(stranger, FollowUpKind.SUMMARY)


# --- HTTP API --------------------------------------------------------------------------------

@pytest.fixture
def api(monkeypatch, client, world):
    service, store, membership, activity, gateway, member = world
    for name, value in (("store", store), ("membership", membership), ("activity", activity), ("gateway", gateway)):
        monkeypatch.setattr(MODULE.service, name, value)
    return client(MODULE.app), world


def test_TC_NTS_20_http_reminders_renewal_and_worker(api):
    http, (service, store, membership, activity, gateway, member) = api
    jobs = http.post(f"/api/notifications/reminders/{member}").json()
    assert [j["offset_days"] for j in jobs] == [7, 3, 1]
    event = membership.renew(member, RENEWED)
    body = {"sequence": event.sequence, "member_id": str(member), "previous_expiry": str(EXPIRY),
            "revised_expiry": str(RENEWED)}
    assert http.post("/api/notifications/renewal-events", json=body).json() == {"applied": True, "cancelled": 3, "scheduled": 3}
    assert http.post("/api/notifications/renewal-events", json=body).json()["applied"] is False
    assert http.post("/api/notifications/renewal-feed/sync").json()["cursor"] == 1
    run = http.post("/api/notifications/reminder-runs", json={"as_of": "2027-01-16T12:00:00Z"}).json()
    assert len(run["sent"]) == 1 and run["suppressed"] == []
    statuses = [j["status"] for j in http.get(f"/api/notifications/reminders/{member}").json()]
    assert statuses.count("CANCELLED") == 3 and statuses.count("ACCEPTED") == 1


def test_TC_NTS_21_http_follow_up_status_send_and_history(api):
    http, (service, store, membership, activity, gateway, member) = api
    status = http.get(f"/api/notifications/members/{member}/follow-up-status").json()
    assert status["status"] == NO_RECORDED_SESSION and "absent" in status["detail"]
    assert http.post(f"/api/notifications/members/{member}/follow-ups", json={"kind": "SUMMARY"}).json()["message"] is None
    activity.summaries[member] = summary(member)
    status = http.get(f"/api/notifications/members/{member}/follow-up-status").json()
    assert status["summary"]["approved_sessions"] == 3
    sent = http.post(f"/api/notifications/members/{member}/follow-ups", json={"kind": "SUMMARY"}).json()
    assert sent["status"] == "ACCEPTED" and sent["message"]["member_id"] == str(member)
    assert len(http.get(f"/api/notifications/members/{member}/messages").json()) == 1
    assert http.post(f"/api/notifications/members/{member}/follow-ups", json={"kind": "OTHER"}).status_code == 422


def test_TC_NTS_22_http_errors_map_to_clear_statuses(api, monkeypatch):
    http, (service, store, membership, activity, gateway, member) = api
    assert http.post(f"/api/notifications/reminders/{uuid4()}").status_code == 404
    membership.down = True
    assert http.post(f"/api/notifications/reminders/{member}").status_code == 503

    def broken(*_a):
        raise psycopg.OperationalError("down")
    monkeypatch.setattr(store, "jobs", broken)
    assert http.get(f"/api/notifications/reminders/{member}").status_code == 503


# --- Adapters --------------------------------------------------------------------------------

def test_TC_NTS_23_http_readers_map_membership_and_scoring_documents():
    member = uuid4()
    docs = {
        f"http://m/api/memberships/{member}": {"member_id": str(member), "expiry_date": "2026-12-24",
                                               "whatsapp_number": "+201001234567"},
        "http://m/api/membership-renewals?after=0&limit=5": {"events": [
            {"sequence": 1, "member_id": str(member), "previous_expiry": "2026-12-24", "revised_expiry": "2027-01-23"}]},
        f"http://s/api/scoring/members/{member}/approved-summary": {
            "approved_sessions": 2, "total_points": 40, "wins": 1, "last_result_id": str(uuid4()),
            "last_session_at": "2026-12-20T18:00:00+00:00"},
    }
    fetch = docs.get
    reader = HttpMembershipReader("http://m/", fetch)
    assert reader.current(member).expiry_date == EXPIRY and reader.current(uuid4()) is None
    assert reader.renewals(0, 5)[0].revised_expiry == RENEWED and reader.renewals(9, 5) == []
    activity = HttpApprovedActivityReader("http://s", fetch)
    assert activity.approved_summary(member).wins == 1 and activity.approved_summary(uuid4()) is None


def test_TC_NTS_24_get_json_maps_404_to_none_and_failures_to_unavailable(monkeypatch):
    def respond(behaviour):
        def fake(url, timeout):
            if isinstance(behaviour, Exception):
                raise behaviour
            return io.BytesIO(json.dumps(behaviour).encode())
        monkeypatch.setattr(clients.urllib.request, "urlopen", fake)

    respond({"ok": True})
    assert get_json("http://x") == {"ok": True}
    respond(urllib.error.HTTPError("http://x", 404, "nf", {}, None))
    assert get_json("http://x") is None
    for failure in (urllib.error.HTTPError("http://x", 500, "err", {}, None), OSError("refused")):
        respond(failure)
        with pytest.raises(DependencyUnavailable):
            get_json("http://x")


def test_TC_NTS_25_the_prototype_gateway_accepts_and_refuses_like_the_real_one():
    gateway = LoggingWhatsAppGateway()
    assert gateway.send("+201001234567", "hi").startswith("wamid.demo-")
    with pytest.raises(MessageSendFailed):
        gateway.send("+9990000000", "hi")


class ScriptedCursor:
    def __init__(self, rows):
        self.rows, self.statements = list(rows), []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        return self

    def fetchone(self):
        return self.rows.pop(0)

    def fetchall(self):
        return self.rows.pop(0)


class ScriptedConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self, row_factory=None):
        return self._cursor

    def execute(self, sql, params=None):
        return self._cursor.execute(sql, params)


class ScriptedSettings:
    def __init__(self, cursor):
        self.cursor = cursor

    def connect(self):
        return ScriptedConnection(self.cursor)


def sql_store(rows):
    cursor = ScriptedCursor(rows)
    return SqlNotificationStore(ScriptedSettings(cursor)), cursor


def job_row(member, status="PENDING", days=7):
    return {"job_id": uuid4(), "member_id": member, "expected_expiry": EXPIRY, "offset_days": days,
            "due_at": at(EXPIRY - timedelta(days=days)), "status": status}


def test_TC_NTS_26_sql_renewal_checks_the_cursor_cancels_schedules_and_advances():
    member = uuid4()
    event = RenewalEvent(4, member, EXPIRY, RENEWED)
    store, cursor = sql_store([{"last_sequence": 3}, [{"job_id": uuid4()}] * 3, {"job_id": 1}, None, {"job_id": 2}])
    assert store.apply_renewal(event, SETTINGS) == (True, 3, 2)
    sql = [s for s, _ in cursor.statements]
    assert sql[0].endswith("FOR UPDATE") and sql[1].startswith("UPDATE reminder_jobs SET status = 'CANCELLED'")
    assert all("ON CONFLICT" in s for s in sql[2:5]) and cursor.statements[-1][1] == (4, "membership-renewals")
    store, cursor = sql_store([{"last_sequence": 4}])
    assert store.apply_renewal(event, SETTINGS) == (False, 0, 0) and len(cursor.statements) == 1


def test_TC_NTS_27_sql_settings_claims_finish_and_messages():
    member = uuid4()
    store, cursor = sql_store([{"gym_timezone": "Africa/Cairo", "send_time": time(10)},
                               [{"offset_days": 7, "offset_id": uuid4()}]])
    assert list(store.settings().offsets) == [7]
    store, cursor = sql_store([[job_row(member, "CLAIMED")]])
    claimed = store.claim_due(at(EXPIRY), 10)
    assert claimed[0].status is JobStatus.CLAIMED and "SKIP LOCKED" in cursor.statements[0][0]
    store, cursor = sql_store([])
    store.finish(claimed[0].job_id, JobStatus.CANCELLED)
    assert cursor.statements[0][1] == ("CANCELLED", claimed[0].job_id)
    message = MessageRecord(uuid4(), member, "RENEWAL", "+201001234567", "text", "reason", "FAILED", claimed[0].job_id)
    store, cursor = sql_store([])
    store.record_reminder(claimed[0], message)
    assert cursor.statements[0][1][5] == f"reminder:{claimed[0].job_id}" and cursor.statements[2][1][0] == "FAILED"
    store, cursor = sql_store([])
    store.record_message(replace(message, status="ACCEPTED"), "followup:key")
    assert cursor.statements[1][1][2] == "ACCEPTED"


def test_TC_NTS_28_sql_reads_and_migration():
    member = uuid4()
    row = {"message_id": uuid4(), "member_id": member, "kind": "ACTIVITY", "recipient": "+201001234567",
           "body": "b", "selection_reason": "r", "status": "ACCEPTED", "job_id": None,
           "provider_message_id": "wamid.x", "created_at": at(EXPIRY)}
    assert sql_store([[job_row(member)]])[0].jobs(member)[0].offset_days == 7
    assert sql_store([None])[0].message_by_dedupe("k") is None
    assert sql_store([row])[0].message_by_dedupe("k").kind == "ACTIVITY"
    assert sql_store([[row]])[0].messages(member)[0].provider_message_id == "wamid.x"
    assert sql_store([{"last_sequence": 9}])[0].cursor() == 9
    store, cursor = sql_store([{"job_id": 1}, None, None, [job_row(member)]])
    assert len(store.schedule(member, EXPIRY, SETTINGS)) == 1
    store, cursor = sql_store([])
    store.migrate()
    assert "reminder_offsets" in cursor.statements[1][0]
    assert isinstance(UUID(str(uuid4())), UUID)
