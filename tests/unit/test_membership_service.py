"""Unit tests for the membership slice: record, renew once and publish the renewal feed.

Every test carries its test-case ID (TC-MSH-<n>) in its name, continuing the
TC-MSH-01..09 contract tests. HTTP tests use the shipped FastAPI app with an
in-memory store; SQL adapter tests use a scripted cursor.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import uuid4

import psycopg
import pytest

from conftest import _load_service_module

MODULE = _load_service_module("membership-service")

from application.memberships import MembershipService  # noqa: E402
from domain.models import (  # noqa: E402
    Membership, MembershipConflict, MembershipNotFound, Renewal, RenewalConflict, RenewalEvent, StaleRenewal,
    normalize_whatsapp,
)
from infrastructure.repository import SqlMembershipStore  # noqa: E402

STAFF = uuid4()


class MemoryStore:
    """In-memory IMembershipStore with the same renewal rules as SqlMembershipStore."""

    def __init__(self):
        self.memberships, self.renewal_records, self.events = {}, {}, []

    def insert(self, membership):
        if membership.member_id in self.memberships:
            return self.memberships[membership.member_id], False
        self.memberships[membership.member_id] = membership
        return membership, True

    def find(self, member_id):
        return self.memberships.get(member_id)

    def renew(self, renewal):
        current = self.memberships.get(renewal.member_id)
        if current is None:
            raise MembershipNotFound
        known = self.renewal_records.get(renewal.renewal_id)
        if known:
            if (known.member_id, known.previous_expiry, known.revised_expiry) != (
                    renewal.member_id, renewal.previous_expiry, renewal.revised_expiry):
                raise RenewalConflict
            return current, next(e for e in self.events if e.renewal_id == renewal.renewal_id), False
        if current.expiry_date != renewal.previous_expiry:
            raise StaleRenewal
        updated = Membership(current.member_id, current.start_date, renewal.revised_expiry,
                             current.whatsapp_number, current.version + 1)
        self.memberships[renewal.member_id] = updated
        self.renewal_records[renewal.renewal_id] = renewal
        event = RenewalEvent(len(self.events) + 1, uuid4(), renewal.renewal_id, renewal.member_id,
                             renewal.previous_expiry, renewal.revised_expiry)
        self.events.append(event)
        return updated, event, True

    def renewals(self, after, limit):
        return [e for e in self.events if e.sequence > after][:limit]


def membership(member=None, expiry=date(2026, 12, 24), phone="+201001234567"):
    return Membership(member or uuid4(), date(2026, 11, 24), expiry, phone)


def test_TC_MSH_10_whatsapp_numbers_are_normalized_and_invalid_terms_rejected():
    assert normalize_whatsapp("+20 100 123-4567") == "+201001234567"
    for bad in ("01001234567", "+0123456789", "+20abc"):
        with pytest.raises(ValueError):
            normalize_whatsapp(bad)
    with pytest.raises(ValueError):
        Membership(uuid4(), date(2026, 12, 2), date(2026, 12, 1), "+201001234567")
    with pytest.raises(ValueError):
        Renewal(uuid4(), uuid4(), date(2026, 12, 24), date(2026, 12, 24), STAFF)
    m = membership(expiry=date(2026, 12, 24))
    assert m.status(date(2026, 12, 24)) == "ACTIVE" and m.status(date(2026, 12, 25)) == "EXPIRED"


def test_TC_MSH_11_recording_is_idempotent_and_different_terms_conflict():
    service = MembershipService(MemoryStore())
    first = membership()
    assert service.record(first) == (first, True)
    assert service.record(first)[1] is False
    with pytest.raises(MembershipConflict):
        service.record(membership(first.member_id, expiry=date(2027, 1, 1)))
    with pytest.raises(MembershipNotFound):
        service.current(uuid4())


def test_TC_MSH_12_a_renewal_moves_the_expiry_once_and_publishes_one_event():
    store = MemoryStore()
    service = MembershipService(store)
    m, _ = service.record(membership())
    renewal = Renewal(uuid4(), m.member_id, m.expiry_date, date(2027, 1, 23), STAFF)
    renewed, event, created = service.renew(renewal)
    assert created and renewed.expiry_date == date(2027, 1, 23) and renewed.version == 2
    assert (event.sequence, event.previous_expiry, event.revised_expiry) == (1, m.expiry_date, date(2027, 1, 23))
    again, same_event, created_again = service.renew(renewal)          # retry of the same request
    assert not created_again and same_event == event and again.version == 2
    assert service.renewals(0, 10) == [event] and service.renewals(1, 10) == []


def test_TC_MSH_13_stale_unknown_and_reused_renewals_are_refused():
    service = MembershipService(MemoryStore())
    m, _ = service.record(membership())
    renewal = Renewal(uuid4(), m.member_id, m.expiry_date, date(2027, 1, 23), STAFF)
    service.renew(renewal)
    with pytest.raises(StaleRenewal):
        service.renew(Renewal(uuid4(), m.member_id, m.expiry_date, date(2027, 2, 1), STAFF))
    with pytest.raises(RenewalConflict):
        service.renew(Renewal(renewal.renewal_id, m.member_id, m.expiry_date, date(2027, 3, 1), STAFF))
    with pytest.raises(MembershipNotFound):
        service.renew(Renewal(uuid4(), uuid4(), m.expiry_date, date(2027, 3, 1), STAFF))


@pytest.fixture
def api(monkeypatch, client):
    memory = MemoryStore()
    for name in ("insert", "find", "renew", "renewals"):
        monkeypatch.setattr(MODULE.store, name, getattr(memory, name))
    return client(MODULE.app)


def test_TC_MSH_14_http_record_renew_and_feed(api):
    member = str(uuid4())
    body = {"member_id": member, "start_date": "2026-11-24", "expiry_date": "2026-12-24",
            "whatsapp_number": "+20 100 123 4567"}
    created = api.post("/api/memberships", json=body)
    assert created.status_code == 201 and created.json()["whatsapp_number"] == "+201001234567"
    assert api.post("/api/memberships", json=body).status_code == 200
    assert api.post("/api/memberships", json={**body, "expiry_date": "2027-01-01"}).status_code == 409
    renewal = {"renewal_id": str(uuid4()), "previous_expiry": "2026-12-24", "revised_expiry": "2027-01-23",
               "recorded_by": str(STAFF)}
    renewed = api.post(f"/api/memberships/{member}/renewals", json=renewal)
    assert renewed.status_code == 201 and renewed.json()["event"]["sequence"] == 1
    assert api.post(f"/api/memberships/{member}/renewals", json=renewal).status_code == 200
    assert api.get(f"/api/memberships/{member}").json()["expiry_date"] == "2027-01-23"
    feed = api.get("/api/membership-renewals?after=0&limit=1").json()
    assert feed["next_cursor"] == 1 and feed["has_more"] is False and len(feed["events"]) == 1
    assert api.get("/api/membership-renewals?after=1").json() == {"events": [], "next_cursor": 1, "has_more": False}


def test_TC_MSH_15_http_errors_map_to_clear_statuses(api, monkeypatch):
    member = str(uuid4())
    assert api.get(f"/api/memberships/{member}").status_code == 404
    bad = {"member_id": member, "start_date": "2026-12-02", "expiry_date": "2026-12-01", "whatsapp_number": "+201001234567"}
    assert api.post("/api/memberships", json=bad).status_code == 422
    api.post("/api/memberships", json={**bad, "start_date": "2026-11-01"})
    stale = {"renewal_id": str(uuid4()), "previous_expiry": "2026-11-30", "revised_expiry": "2027-01-01",
             "recorded_by": str(STAFF)}
    response = api.post(f"/api/memberships/{member}/renewals", json=stale)
    assert response.status_code == 409 and "changed" in response.json()["detail"]

    def broken(*_a):
        raise psycopg.OperationalError("down")
    monkeypatch.setattr(MODULE.store, "find", broken)
    assert api.get(f"/api/memberships/{member}").status_code == 503


# --- SQL adapter ----------------------------------------------------------------------------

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


class ScriptedSettings:
    def __init__(self, cursor):
        self.cursor = cursor

    def connect(self):
        return ScriptedConnection(self.cursor)


def row(member, expiry=date(2026, 12, 24), version=1):
    return {"member_id": member, "start_date": date(2026, 11, 24), "expiry_date": expiry,
            "whatsapp_number": "+201001234567", "version": version, "updated_at": datetime.now(timezone.utc)}


def test_TC_MSH_16_sql_renewal_locks_the_member_and_writes_record_and_event_together():
    member = uuid4()
    renewal = Renewal(uuid4(), member, date(2026, 12, 24), date(2027, 1, 23), STAFF)
    cursor = ScriptedCursor([row(member), None, row(member, date(2027, 1, 23), 2), {"last_sequence": 7}])
    membership_row, event, created = SqlMembershipStore(ScriptedSettings(cursor)).renew(renewal)
    sql = [s for s, _ in cursor.statements]
    assert sql[0].endswith("FOR UPDATE") and sql[2].startswith("UPDATE memberships")
    assert sql[3].startswith("INSERT INTO renewal_records") and sql[4].startswith("UPDATE renewal_feed_state")
    assert sql[5].startswith("INSERT INTO renewal_outbox") and event.sequence == 7 and created
    assert membership_row.expiry_date == date(2027, 1, 23)


def test_TC_MSH_17_sql_renewal_detects_retries_conflicts_stale_and_missing_rows():
    member = uuid4()
    renewal = Renewal(uuid4(), member, date(2026, 12, 24), date(2027, 1, 23), STAFF)
    known = {"sequence": 3, "event_id": uuid4(), "renewal_id": renewal.renewal_id, "member_id": member,
             "previous_expiry": date(2026, 12, 24), "revised_expiry": date(2027, 1, 23)}
    store = lambda rows: SqlMembershipStore(ScriptedSettings(ScriptedCursor(rows)))  # noqa: E731
    _, event, created = store([row(member, date(2027, 1, 23)), known]).renew(renewal)
    assert not created and event.sequence == 3
    with pytest.raises(RenewalConflict):
        store([row(member), {**known, "revised_expiry": date(2027, 2, 1)}]).renew(renewal)
    with pytest.raises(StaleRenewal):
        store([row(member, date(2026, 12, 31)), None]).renew(renewal)
    with pytest.raises(MembershipNotFound):
        store([None]).renew(renewal)


def test_TC_MSH_18_sql_insert_find_and_feed_map_rows():
    member = uuid4()
    m = membership(member)
    assert SqlMembershipStore(ScriptedSettings(ScriptedCursor([row(member)]))).insert(m)[1] is True
    stored, created = SqlMembershipStore(ScriptedSettings(ScriptedCursor([None, row(member)]))).insert(m)
    assert not created and stored.member_id == member
    assert SqlMembershipStore(ScriptedSettings(ScriptedCursor([None]))).find(member) is None
    assert SqlMembershipStore(ScriptedSettings(ScriptedCursor([row(member)]))).find(member).version == 1
    event = {"sequence": 1, "event_id": uuid4(), "renewal_id": uuid4(), "member_id": member,
             "previous_expiry": date(2026, 12, 24), "revised_expiry": date(2027, 1, 23)}
    cursor = ScriptedCursor([[event]])
    assert SqlMembershipStore(ScriptedSettings(cursor)).renewals(0, 5)[0].sequence == 1
    assert cursor.statements[0][1] == (0, 5)
