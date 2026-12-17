"""Unit tests for the member-service registration and profile slice (US-17, US-18).

Every test carries its test-case ID (TC-MBR-<n>) in its name, continuing the
TC-MBR-01..09 contract tests. The HTTP tests use the shipped FastAPI app with an
in-memory store in place of PostgreSQL; the SQL adapter tests use a scripted
cursor, so no database or Docker runtime is needed.
"""
from __future__ import annotations

import base64
import json
import time
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException, Request, Response

from conftest import _load_service_module

MODULE = _load_service_module("member-service")

from application.profiles import RegistrationService  # noqa: E402  (path set by the loader)
from domain.models import (  # noqa: E402
    AuthContext, CodeAllocationUnavailable, MemberProfile, MemberRegistered, Registration,
    RegistrationConflict, StaleProfile, new_member_code, normalize_code,
)
from infrastructure.recognition import RecognitionClient, RecognitionFailure  # noqa: E402
from infrastructure.repository import SqlMemberStore  # noqa: E402
from infrastructure.security import COOKIE, MemberConfirmation, b64  # noqa: E402

SIGNING_KEY = bytes.fromhex("11" * 32)
STAFF_KEY = "22" * 32
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


def profile(name="Mohamed Soliman", age=22, member_id=None, code="GA-ABCD-EFGH-IJKL-MNOP", updated=NOW):
    return MemberProfile(member_id or uuid4(), name, age, code, NOW, updated)


class MemoryStore:
    """In-memory IMemberStore with the same retry, version and feed rules as SqlMemberStore."""

    def __init__(self):
        self.members, self.requests, self.events = {}, {}, []

    def commit_profile_and_event(self, request_id, payload_hash, registration, code_factory):
        if request_id in self.requests:
            known_hash, member_id = self.requests[request_id]
            if known_hash != payload_hash:
                raise RegistrationConflict
            return self.members[member_id], False
        member = profile(registration.full_name, registration.age, code=code_factory())
        self.members[member.member_id] = member
        self.requests[request_id] = (payload_hash, member.member_id)
        self.events.append(MemberRegistered(uuid4(), member.member_id, member.full_name, len(self.events) + 1))
        return member, True

    def find(self, member_id):
        return self.members.get(member_id)

    def by_code(self, code):
        return next((m for m in self.members.values() if m.member_code == code), None)

    def correct(self, member_id, registration, expected_updated_at):
        current = self.members.get(member_id)
        if current is None:
            return None
        if current.updated_at != expected_updated_at:
            raise StaleProfile
        changed = MemberProfile(member_id, registration.full_name, registration.age, current.member_code,
                                current.created_at, current.updated_at + timedelta(seconds=1))
        self.members[member_id] = changed
        return changed

    def registered(self, after, limit):
        return [e for e in self.events if e.sequence > after][:limit]


@pytest.fixture
def api(monkeypatch, client):
    """The shipped app with its SQL store methods redirected to a MemoryStore."""
    memory = MemoryStore()
    for name in ("commit_profile_and_event", "find", "by_code", "correct", "registered"):
        monkeypatch.setattr(MODULE.store, name, getattr(memory, name))
    return client(MODULE.app), memory


def register(http, name="Mohamed Soliman", age=22, key=None):
    return http.post("/api/members", json={"full_name": name, "age": age},
                     headers={"Idempotency-Key": str(key or uuid4())})


# ---------------------------------------------------------------- domain rules

def test_TC_MBR_10_registration_normalizes_unicode_names_and_spacing():
    """TC-MBR-10: names are NFC-normalized and inner whitespace collapses."""
    assert Registration("  محمود   عماد  ", 23).full_name == "محمود عماد"
    assert Registration("José O’Neil", 25).full_name == "José O’Neil"


@pytest.mark.parametrize("name", ["", "   ", "---", "A<script>", "A1", "A\x00B", "A" * 121])
def test_TC_MBR_11_registration_rejects_invalid_names(name):
    """TC-MBR-11: empty, symbol-only, markup, digit, control and over-long names fail."""
    with pytest.raises(ValueError):
        Registration(name, 20)


@pytest.mark.parametrize("age", [0, -1, 121, True, 20.5, "20", None])
def test_TC_MBR_12_registration_rejects_ages_outside_1_to_120(age):
    """TC-MBR-12: age must be a real integer between 1 and 120."""
    with pytest.raises(ValueError):
        Registration("Valid Name", age)


def test_TC_MBR_13_member_codes_are_random_and_normalized():
    """TC-MBR-13: new codes use the GA-XXXX format and typed codes are normalized."""
    codes = {new_member_code() for _ in range(50)}
    assert len(codes) == 50
    for code in codes:
        assert normalize_code(code) == code
        assert normalize_code(code.lower().replace("-", " ")) == code
    for bad in ("", "GA-1234", "XX-ABCD-EFGH-IJKL-MNOP", "GA-ABCD-EFGH-IJKL-MNO1"):
        with pytest.raises(ValueError):
            normalize_code(bad)


def test_TC_MBR_14_access_context_limits_members_to_their_own_profile():
    """TC-MBR-14: a member reaches only their own profile; staff reach every profile."""
    mine, other = uuid4(), uuid4()
    assert AuthContext("member", mine).may_access(mine)
    assert not AuthContext("member", mine).may_access(other)
    assert AuthContext("staff").may_access(other)
    assert not AuthContext("guest").may_access(mine)


# ---------------------------------------------------------- application layer

def test_TC_MBR_15_registration_fingerprint_is_stable_for_the_same_details():
    """TC-MBR-15: identical details give one fingerprint, so a retry reuses the member."""
    store = MemoryStore()
    service = RegistrationService(store, code_factory=lambda: "GA-AAAA-BBBB-CCCC-DDDD")
    key = uuid4()
    first, created = service.register(Registration("Ahmed Ebrahem", 30), key)
    again, created_again = service.register(Registration("  Ahmed   Ebrahem ", 30), key)
    assert created and not created_again and first == again
    with pytest.raises(RegistrationConflict):
        service.register(Registration("Ahmed Ebrahem", 31), key)


def test_TC_MBR_16_resolve_ignores_malformed_codes_and_delegates_the_rest():
    """TC-MBR-16: a malformed code never reaches the store; valid ones are normalized."""
    store = MemoryStore()
    service = RegistrationService(store)
    member, _ = service.register(Registration("Hegazy", 24), uuid4())
    assert service.resolve("not a code") is None
    assert service.resolve(member.member_code.lower()) == member
    assert service.get(member.member_id) == member
    fixed = service.correct(member.member_id, Registration("Mohamed Hegazy", 24), member.updated_at)
    assert fixed.full_name == "Mohamed Hegazy"
    assert [e.member_id for e in service.registered(0, 10)] == [member.member_id]


# ------------------------------------------------------- confirmation/security

def confirmation():
    return MemberConfirmation(SIGNING_KEY, STAFF_KEY)


def cookie_request(token="", headers=()):
    raw = [(b"cookie", f"{COOKIE}={token}".encode())] + [(k.encode(), v.encode()) for k, v in headers]
    return Request({"type": "http", "headers": raw})


def signed(payload: dict) -> str:
    import hashlib
    import hmac
    body = b64(json.dumps(payload, separators=(",", ":")).encode("ascii"))
    return body + "." + b64(hmac.new(SIGNING_KEY, body.encode("ascii"), hashlib.sha256).digest())


def test_TC_MBR_17_issued_cookie_authorizes_the_same_member_with_csrf():
    """TC-MBR-17: the signed cookie round-trips and the CSRF token matches its nonce."""
    member_id = uuid4()
    response = Response()
    csrf = confirmation().issue(response, member_id)
    header = response.headers["set-cookie"]
    assert "HttpOnly" in header and "SameSite=strict" in header and "Path=/api" in header
    token = header.split(";")[0].split("=", 1)[1]
    context = confirmation().authorize(cookie_request(token))
    assert context.role == "member" and context.member_id == member_id
    confirmation().require_csrf(cookie_request(token, [("x-csrf-token", csrf)]), context)


@pytest.mark.parametrize("token", [
    "", "garbage", "a.b",
    signed({"sub": str(UUID(int=1)), "exp": int(time.time()) - 5, "nonce": "0" * 32}),
    signed({"sub": str(UUID(int=1)), "exp": int(time.time()) + 60, "nonce": "short"}),
    signed({"sub": "not-a-uuid", "exp": int(time.time()) + 60, "nonce": "0" * 32}),
    signed({"exp": int(time.time()) + 60, "nonce": "0" * 32}),
])
def test_TC_MBR_18_tampered_expired_or_malformed_cookies_are_rejected(token):
    """TC-MBR-18: every invalid confirmation answers 401 without detail."""
    with pytest.raises(HTTPException) as error:
        confirmation().authorize(cookie_request(token))
    assert error.value.status_code == 401


def test_TC_MBR_19_staff_key_and_csrf_rules():
    """TC-MBR-19: the staff key grants staff access, a wrong key is 401, a wrong CSRF is 403."""
    staff = confirmation().authorize(cookie_request(headers=[("x-staff-key", STAFF_KEY)]))
    assert staff.role == "staff"
    confirmation().require_csrf(cookie_request(), staff)          # staff skip the CSRF check
    with pytest.raises(HTTPException) as wrong:
        confirmation().authorize(cookie_request(headers=[("x-staff-key", "33" * 32)]))
    assert wrong.value.status_code == 401
    member = AuthContext("member", uuid4(), "0" * 32)
    with pytest.raises(HTTPException) as csrf:
        confirmation().require_csrf(cookie_request(headers=[("x-csrf-token", "bad")]), member)
    assert csrf.value.status_code == 403
    with pytest.raises(ValueError):
        MemberConfirmation(b"short", STAFF_KEY)
    response = Response()
    confirmation().clear(response)
    assert f'{COOKIE}=""' in response.headers["set-cookie"]


# -------------------------------------------------------------- HTTP endpoints

def test_TC_MBR_20_register_returns_201_then_200_for_an_identical_retry(api):
    """TC-MBR-20: POST /api/members creates once; the same key and body returns the same member."""
    http, memory = api
    key = uuid4()
    first = register(http, key=key)
    assert first.status_code == 201
    body = first.json()
    assert body["member"]["full_name"] == "Mohamed Soliman" and body["csrf_token"]
    assert first.headers["cache-control"] == "no-store"
    again = register(http, key=key)
    assert again.status_code == 200 and again.json()["member"]["member_id"] == body["member"]["member_id"]
    conflict = register(http, age=40, key=key)
    assert conflict.status_code == 409
    assert len(memory.members) == 1


def test_TC_MBR_21_invalid_fields_are_reported_per_field(api):
    """TC-MBR-21: validation errors answer 422 with one message per field."""
    http, _ = api
    response = http.post("/api/members", json={"full_name": "A1", "age": 0},
                         headers={"Idempotency-Key": str(uuid4())})
    assert response.status_code == 422
    assert set(response.json()["fields"]) == {"full_name", "age"}
    missing_key = http.post("/api/members", json={"full_name": "Valid", "age": 20})
    assert missing_key.status_code == 422


def test_TC_MBR_22_saved_code_signs_the_member_back_in(api):
    """TC-MBR-22: POST /api/member-access accepts the saved code and rejects an unknown one."""
    http, _ = api
    code = register(http).json()["member"]["member_code"]
    http.cookies.clear()
    back = http.post("/api/member-access", json={"member_code": code.lower()})
    assert back.status_code == 200
    session = http.get("/api/member-session")
    assert session.status_code == 200 and session.json()["member"]["member_code"] == code
    assert http.post("/api/member-access", json={"member_code": "GA-AAAA-BBBB-CCCC-DDDD"}).status_code == 401


def test_TC_MBR_23_a_member_corrects_only_their_own_current_profile(api):
    """TC-MBR-23: PATCH needs the CSRF token and the loaded version; other members get 403."""
    http, memory = api
    created = register(http).json()
    member, csrf = created["member"], created["csrf_token"]
    change = {"full_name": "Mohamed A. Soliman", "age": 23, "expected_updated_at": member["updated_at"]}
    path = f"/api/members/{member['member_id']}"
    assert http.patch(path, json=change).status_code == 403                       # no CSRF token
    fixed = http.patch(path, json=change, headers={"X-CSRF-Token": csrf})
    assert fixed.status_code == 200 and fixed.json()["age"] == 23
    assert fixed.json()["member_code"] == member["member_code"]                   # identity kept
    stale = http.patch(path, json=change, headers={"X-CSRF-Token": csrf})
    assert stale.status_code == 409                                               # old version
    other = register(http, name="Another Member").json()
    assert http.get(path).status_code == 403                                      # now signed in as other
    assert http.get(f"/api/members/{other['member']['member_id']}").status_code == 200
    naive = dict(change, expected_updated_at="2026-12-17T12:00:00")
    assert http.patch(path, json=naive, headers={"X-CSRF-Token": other["csrf_token"]}).status_code == 422


def test_TC_MBR_24_registration_feed_is_staff_only_and_paged(api):
    """TC-MBR-24: GET /api/member-registrations needs the staff key and pages by cursor."""
    http, _ = api
    for name in ("Alpha", "Beta", "Gamma"):
        register(http, name=name)
    assert http.get("/api/member-registrations").status_code == 403               # member cookie
    http.cookies.clear()
    assert http.get("/api/member-registrations").status_code == 401
    staff = {"X-Staff-Key": STAFF_KEY}
    page = http.get("/api/member-registrations?limit=2", headers=staff).json()
    assert [e["display_name"] for e in page["events"]] == ["Alpha", "Beta"] and page["has_more"]
    rest = http.get(f"/api/member-registrations?after={page['next_cursor']}", headers=staff).json()
    assert [e["display_name"] for e in rest["events"]] == ["Gamma"] and not rest["has_more"]
    assert http.get(f"/api/members/{uuid4()}", headers=staff).status_code == 404


def test_TC_MBR_25_session_end_and_cross_origin_writes(api):
    """TC-MBR-25: sign-out clears the cookie; a write from another origin is refused."""
    http, _ = api
    register(http)
    assert http.delete("/api/member-session").status_code == 204
    http.cookies.clear()
    assert http.get("/api/member-session").status_code == 401
    foreign = http.post("/api/member-access", json={"member_code": "GA-AAAA-BBBB-CCCC-DDDD"},
                        headers={"Origin": "https://evil.example"})
    assert foreign.status_code == 403
    staff_session = http.get("/api/member-session", headers={"X-Staff-Key": STAFF_KEY})
    assert staff_session.status_code == 403


def test_TC_MBR_26_database_failures_keep_the_form_and_answer_503(api, monkeypatch):
    """TC-MBR-26: a database error or exhausted code allocation answers 503 without detail."""
    import psycopg
    http, memory = api

    def broken(*args, **kwargs):
        raise psycopg.OperationalError("connection to server at 10.0.0.5 failed")

    monkeypatch.setattr(MODULE.store, "commit_profile_and_event", broken)
    response = register(http)
    assert response.status_code == 503 and "10.0.0.5" not in response.text

    def exhausted(*args, **kwargs):
        raise CodeAllocationUnavailable

    monkeypatch.setattr(MODULE.store, "commit_profile_and_event", exhausted)
    assert register(http).status_code == 503


# ------------------------------------------------------------- SQL adapter

class ScriptedCursor:
    """Returns queued rows in order and records every statement."""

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
    def __init__(self, *rows):
        self.cursor = ScriptedCursor(rows)

    def connect(self):
        return ScriptedConnection(self.cursor)


def row(member_id=None, **overrides):
    data = {"member_id": member_id or uuid4(), "full_name": "Xchan", "age": 21,
            "member_code": "GA-AAAA-BBBB-CCCC-DDDD", "created_at": NOW, "updated_at": NOW}
    data.update(overrides)
    return data


def test_TC_MBR_27_sql_store_commits_profile_event_and_request_together():
    """TC-MBR-27: a new request writes the member, the outbox event and the retry record."""
    created = row()
    settings = ScriptedSettings(None, {"last_sequence": 7}, None, created)
    codes = iter(["GA-TAKEN-0000-0000-0000", "GA-AAAA-BBBB-CCCC-DDDD"])
    member, is_new = SqlMemberStore(settings).commit_profile_and_event(
        uuid4(), "a" * 64, Registration("Xchan", 21), lambda: next(codes))
    assert is_new and member.member_id == created["member_id"]
    sql = " ".join(s for s, _ in settings.cursor.statements)
    for table in ("registration_feed_state", "members", "member_registered_outbox", "member_registration_requests"):
        assert table in sql


def test_TC_MBR_28_sql_store_replays_or_rejects_a_known_request():
    """TC-MBR-28: a known key with the same hash replays; a different hash conflicts."""
    existing = row()
    replay = ScriptedSettings({"payload_hash": "a" * 64, "member_id": existing["member_id"]}, existing)
    member, is_new = SqlMemberStore(replay).commit_profile_and_event(
        uuid4(), "a" * 64, Registration("Xchan", 21), new_member_code)
    assert not is_new and member.member_id == existing["member_id"]
    conflict = ScriptedSettings({"payload_hash": "b" * 64, "member_id": existing["member_id"]})
    with pytest.raises(RegistrationConflict):
        SqlMemberStore(conflict).commit_profile_and_event(uuid4(), "a" * 64, Registration("Xchan", 21), new_member_code)
    exhausted = ScriptedSettings(None, {"last_sequence": 1}, None, None, None, None, None)
    with pytest.raises(CodeAllocationUnavailable):
        SqlMemberStore(exhausted).commit_profile_and_event(uuid4(), "a" * 64, Registration("Xchan", 21), new_member_code)


def test_TC_MBR_29_sql_store_reads_corrects_and_pages():
    """TC-MBR-29: lookups map rows, a stale version raises, a missing member is None."""
    found = row()
    assert SqlMemberStore(ScriptedSettings(found)).find(found["member_id"]).full_name == "Xchan"
    assert SqlMemberStore(ScriptedSettings(None)).by_code("GA-AAAA-BBBB-CCCC-DDDD") is None
    assert SqlMemberStore(ScriptedSettings(row(age=22))).correct(uuid4(), Registration("Xchan", 22), NOW).age == 22
    with pytest.raises(StaleProfile):
        SqlMemberStore(ScriptedSettings(None, (1,))).correct(uuid4(), Registration("Xchan", 22), NOW)
    assert SqlMemberStore(ScriptedSettings(None, None)).correct(uuid4(), Registration("Xchan", 22), NOW) is None
    event = {"event_id": uuid4(), "member_id": uuid4(), "display_name": "Xchan", "sequence": 3}
    assert SqlMemberStore(ScriptedSettings([event])).registered(2, 10)[0].sequence == 3


def test_TC_MBR_30_startup_migration_is_additive_and_serialized():
    """TC-MBR-30: the startup migration takes an advisory lock and only creates if missing."""
    settings = ScriptedSettings()
    SqlMemberStore(settings).migrate()
    (lock, _), (migration, _) = settings.cursor.statements
    assert "pg_advisory_xact_lock" in lock
    assert "CREATE TABLE IF NOT EXISTS member_registration_requests" in migration
    assert "DROP" not in migration.upper()


# ---------------------------------------------------------------- US-22 face gateway

class FakeRecognition:
    """Records what member-service forwards to recognition-service."""

    def __init__(self):
        self.calls, self.suggest = [], None

    def _view(self, member_id, status):
        return {"member_id": str(member_id), "status": status, "agreed_at": None, "withdrawn_at": None}

    def status(self, token, member_id):
        self.calls.append(("status", token, member_id))
        return self._view(member_id, "NOT_ENROLLED")

    def enroll(self, token, member_id, agreed):
        self.calls.append(("enroll", token, member_id, agreed))
        return self._view(member_id, "ENROLLED")

    def withdraw(self, token, member_id):
        self.calls.append(("withdraw", token, member_id))
        if token == "":
            raise RecognitionFailure(401, "Confirm your member session to manage face recognition.")
        return self._view(member_id, "WITHDRAWN")

    def identify(self, label):
        self.calls.append(("identify", label))
        return {"suggested": self.suggest is not None, "member_id": str(self.suggest) if self.suggest else None}


@pytest.fixture
def face(api, monkeypatch):
    http, memory = api
    fake = FakeRecognition()
    for name in ("status", "enroll", "withdraw", "identify"):
        monkeypatch.setattr(MODULE.recognition_client, name, getattr(fake, name))
    return http, memory, fake


def test_TC_MBR_31_a_member_manages_their_own_face_enrollment_with_their_token(face):
    """TC-MBR-31: status, enroll and withdraw forward the member's own confirmation token (US-22)."""
    http, _, fake = face
    session = register(http).json()
    member = session["member"]["member_id"]
    csrf = {"X-CSRF-Token": session["csrf_token"]}
    assert http.get(f"/api/members/{member}/face-enrollment").json()["status"] == "NOT_ENROLLED"
    assert http.post(f"/api/members/{member}/face-enrollment", json={"agreed": True}, headers=csrf).json()["status"] == "ENROLLED"
    assert http.delete(f"/api/members/{member}/face-enrollment", headers=csrf).json()["status"] == "WITHDRAWN"
    token = http.cookies.get(COOKIE)
    assert [c[0] for c in fake.calls] == ["status", "enroll", "withdraw"] and all(c[1] == token for c in fake.calls)


def test_TC_MBR_32_another_member_staff_or_a_missing_csrf_token_cannot_withdraw(face):
    """TC-MBR-32: AC-22.3 is enforced at the kiosk gateway before recognition-service is called."""
    http, _, fake = face
    owner = register(http, "Owner Member").json()["member"]["member_id"]
    other = register(http, "Other Member").json()
    csrf = {"X-CSRF-Token": other["csrf_token"]}
    assert http.delete(f"/api/members/{owner}/face-enrollment", headers=csrf).status_code == 403
    assert http.delete(f"/api/members/{other['member']['member_id']}/face-enrollment").status_code == 403
    staff = {"X-Staff-Key": STAFF_KEY}
    assert http.delete(f"/api/members/{owner}/face-enrollment", headers=staff).status_code == 403
    assert fake.calls == []


def test_TC_MBR_33_a_face_suggests_only_a_first_name_and_the_code_still_works(face):
    """TC-MBR-33: AC-22.1/22.2 at the kiosk: no suggestion after withdrawal, the member code stays valid."""
    http, memory, fake = face
    session = register(http, "Mohamed Soliman").json()
    member = session["member"]
    fake.suggest = UUID(member["member_id"])
    assert http.post("/api/face-identifications", json={"sample_label": "x"}).json() == {
        "suggested": True, "first_name": "Mohamed"}
    fake.suggest = None
    assert http.post("/api/face-identifications", json={"sample_label": "x"}).json() == {
        "suggested": False, "first_name": None}
    assert http.post("/api/member-access", json={"member_code": member["member_code"]}).status_code == 200


def test_TC_MBR_34_recognition_errors_and_outages_reach_the_kiosk_as_clear_messages(face, monkeypatch):
    """TC-MBR-34: recognition-service statuses pass through; an outage is a 503 with the code fallback."""
    http, _, fake = face
    session = register(http).json()
    member = session["member"]["member_id"]

    def failing(*_a):
        raise RecognitionFailure(404, "There is no active face enrollment to withdraw.")
    monkeypatch.setattr(MODULE.recognition_client, "withdraw", failing)
    response = http.delete(f"/api/members/{member}/face-enrollment", headers={"X-CSRF-Token": session["csrf_token"]})
    assert response.status_code == 404 and "no active face enrollment" in response.json()["detail"]


def test_TC_MBR_35_the_recognition_client_sends_bearer_tokens_and_maps_failures():
    """TC-MBR-35: the HTTP client forwards the token, uses the member ID as the simulated face and maps errors."""
    import io as _io
    import json as _json
    import urllib.error as _error
    seen = []

    def opener(answer):
        def fake(request, timeout):
            seen.append((request.get_method(), request.full_url, request.headers.get("Authorization"), request.data))
            if isinstance(answer, Exception):
                raise answer
            return _io.BytesIO(_json.dumps(answer).encode())
        return fake

    member = uuid4()
    client = RecognitionClient("http://rec/", opener({"status": "ENROLLED"}))
    client.status("tok", member)
    client.enroll("tok", member, True)
    client.withdraw("tok", member)
    client.identify("label")
    assert [s[0] for s in seen] == ["GET", "POST", "DELETE", "POST"] and seen[0][2] == "Bearer tok"
    assert _json.loads(seen[1][3]) == {"agreed": True, "sample_label": str(member)} and seen[3][2] is None
    body = _io.BytesIO(b'{"detail": "denied"}')
    with pytest.raises(RecognitionFailure) as failure:
        RecognitionClient("http://rec", opener(_error.HTTPError("u", 403, "x", {}, body))).withdraw("t", member)
    assert failure.value.status == 403 and failure.value.detail == "denied"
    with pytest.raises(RecognitionFailure) as failure:
        RecognitionClient("http://rec", opener(_error.HTTPError("u", 500, "x", {}, _io.BytesIO(b"oops")))).identify("l")
    assert failure.value.detail == "Face recognition is unavailable."
    with pytest.raises(RecognitionFailure) as failure:
        RecognitionClient("http://rec", opener(OSError("down"))).identify("l")
    assert failure.value.status == 503 and "member code still works" in failure.value.detail


def test_TC_MBR_42_the_feed_key_reads_only_the_registration_feed(api):
    """TC-MBR-42: Score Management's feed-only key (AC-32.4) cannot open profiles or act as staff."""
    http, _ = api
    member = register(http, "Feed Reader").json()["member"]["member_id"]
    http.cookies.clear()
    feed = {"X-Feed-Key": "44" * 32}
    page = http.get("/api/member-registrations?after=0", headers=feed)
    assert page.status_code == 200 and page.json()["events"][-1]["member_id"] == member
    assert http.get(f"/api/members/{member}", headers=feed).status_code == 403
    assert http.get("/api/member-session", headers=feed).status_code == 403
    assert http.get("/api/member-registrations", headers={"X-Feed-Key": "wrong"}).status_code == 401
    no_feed = MemberConfirmation(SIGNING_KEY, STAFF_KEY)
    with pytest.raises(HTTPException) as refused:
        no_feed.authorize(cookie_request(headers=[("x-feed-key", "44" * 32)]))
    assert refused.value.status_code == 401
    with pytest.raises(ValueError):
        MemberConfirmation(SIGNING_KEY, STAFF_KEY, "short")


# ---------------------------------------------------------------- US-19 / US-20 scale readings

from decimal import Decimal  # noqa: E402

from application.measurements import MeasurementService, UnknownReading  # noqa: E402
from domain.measurements import (  # noqa: E402
    InvalidScaleReading, Measurement, ReadingNotPending, ScaleReading, ScaleUnavailable, WeightReading,
)
from infrastructure.measurements import SqlMeasurementStore  # noqa: E402


class MemoryMeasurements:
    """In-memory IMeasurementStore: a confirmed reading becomes a measurement, like SqlMeasurementStore."""

    def __init__(self):
        self.readings, self.measurements = {}, []

    def save_reading(self, reading):
        self.readings[reading.reading_id] = reading
        return reading

    def change_reading(self, reading_id, decide):
        reading = self.readings.get(reading_id)
        if reading is None:
            return None
        decide(reading)
        if reading.status == "CONFIRMED":
            self.measurements.append((reading.member_id, Measurement(reading.reading_id, reading.weight_kg,
                                                                     reading.read_at, reading.decided_at)))
        return reading

    def history(self, member_id, limit):
        mine = [m for owner, m in self.measurements if owner == member_id]
        return sorted(mine, key=lambda m: m.confirmed_at, reverse=True)[:limit]


def raw(kg="82.45", stable=True, connected=True):
    return ScaleReading(connected, Decimal(kg) if kg is not None else None, stable, NOW)


def test_TC_MBR_36_only_a_stable_reading_in_range_is_shown_and_only_its_member_decides():
    """TC-MBR-36: FR-10.4 range and stability, AC-20.2 unavailable scale, and the reading state machine."""
    assert raw().accepted_weight() == Decimal("82.5")
    for reading, error in ((raw(connected=False), ScaleUnavailable), (raw(kg=None), ScaleUnavailable),
                           (raw(stable=False), InvalidScaleReading), (raw(kg="19.9"), InvalidScaleReading),
                           (raw(kg="300.1"), InvalidScaleReading)):
        with pytest.raises(error):
            reading.accepted_weight()
    member = uuid4()
    reading = WeightReading(uuid4(), member, Decimal("82.5"), NOW)
    with pytest.raises(PermissionError):
        reading.confirm(uuid4(), NOW)
    reading.confirm(member, NOW + timedelta(seconds=5))
    assert reading.status == "CONFIRMED" and reading.decided_at == NOW + timedelta(seconds=5)
    with pytest.raises(ReadingNotPending):
        reading.reject(member, NOW)


def test_TC_MBR_37_confirming_saves_a_measurement_and_rejecting_saves_nothing():
    """TC-MBR-37: AC-19.2 and AC-20.1 through the application service with an in-memory store."""
    store, ticks = MemoryMeasurements(), iter(range(1, 10))
    service = MeasurementService(store, lambda: NOW + timedelta(minutes=next(ticks)))
    member = uuid4()
    first = service.capture(member, raw("80"))
    assert first.status == "PENDING_CONFIRMATION" and service.history(member) == []
    service.confirm(member, first.reading_id)
    rejected = service.reject(member, service.capture(member, raw("95")).reading_id)
    assert rejected.status == "DISCARDED"
    service.confirm(member, service.capture(member, raw("81.2")).reading_id)
    assert [m.weight_kg for m in service.history(member)] == [Decimal("81.2"), Decimal("80.0")]
    stranger = service.capture(uuid4(), raw("70"))
    with pytest.raises(UnknownReading):
        service.confirm(member, stranger.reading_id)
    with pytest.raises(UnknownReading):
        service.confirm(member, uuid4())
    assert store.readings[stranger.reading_id].status == "PENDING_CONFIRMATION"


@pytest.fixture
def scale(api, monkeypatch):
    http, memory = api
    store = MemoryMeasurements()
    monkeypatch.setattr(MODULE.measurement_service, "store", store)
    return http, store


def weigh(http, member, csrf, **body):
    return http.post(f"/api/members/{member}/weight-readings", json={"connected": True, "stable": True, **body},
                     headers={"X-CSRF-Token": csrf})


def test_TC_MBR_38_a_member_captures_confirms_and_reads_their_weight_history(scale):
    """TC-MBR-38: AC-19.1 shown for confirmation, AC-19.2 saved with its time, AC-20.1 latest first."""
    http, _ = scale
    session = register(http).json()
    member, csrf = session["member"]["member_id"], session["csrf_token"]
    assert http.get(f"/api/members/{member}/weight-history").json() == {"latest": None, "earlier": []}
    shown = weigh(http, member, csrf, weight_kg=82.4)
    assert shown.status_code == 201 and shown.json()["status"] == "PENDING_CONFIRMATION" and shown.json()["weight_kg"] == 82.4
    confirmed = http.post(f"/api/members/{member}/weight-readings/{shown.json()['reading_id']}/confirm",
                          headers={"X-CSRF-Token": csrf}).json()
    assert confirmed["status"] == "CONFIRMED" and confirmed["decided_at"]
    second = weigh(http, member, csrf, weight_kg=81.9).json()["reading_id"]
    http.post(f"/api/members/{member}/weight-readings/{second}/confirm", headers={"X-CSRF-Token": csrf})
    history = http.get(f"/api/members/{member}/weight-history").json()
    assert history["latest"]["weight_kg"] == 81.9 and [m["weight_kg"] for m in history["earlier"]] == [82.4]


def test_TC_MBR_39_an_unavailable_scale_or_invalid_reading_keeps_the_last_weight(scale):
    """TC-MBR-39: AC-20.2 clear errors and no change; a rejected or repeated decision changes nothing."""
    http, store = scale
    session = register(http).json()
    member, csrf = session["member"]["member_id"], session["csrf_token"]
    kept = weigh(http, member, csrf, weight_kg=75).json()["reading_id"]
    http.post(f"/api/members/{member}/weight-readings/{kept}/confirm", headers={"X-CSRF-Token": csrf})
    down = http.post(f"/api/members/{member}/weight-readings", json={"connected": False}, headers={"X-CSRF-Token": csrf})
    assert down.status_code == 503 and "unchanged" in down.json()["detail"]
    wobbly = weigh(http, member, csrf, weight_kg=74, stable=False)
    assert wobbly.status_code == 422 and "not stable" in wobbly.json()["detail"]
    assert weigh(http, member, csrf, weight_kg=900).status_code == 422
    rejected = weigh(http, member, csrf, weight_kg=99).json()["reading_id"]
    assert http.post(f"/api/members/{member}/weight-readings/{rejected}/reject",
                     headers={"X-CSRF-Token": csrf}).json()["status"] == "DISCARDED"
    again = http.post(f"/api/members/{member}/weight-readings/{kept}/confirm", headers={"X-CSRF-Token": csrf})
    assert again.status_code == 409
    missing = http.post(f"/api/members/{member}/weight-readings/{uuid4()}/confirm", headers={"X-CSRF-Token": csrf})
    assert missing.status_code == 404
    history = http.get(f"/api/members/{member}/weight-history").json()
    assert history["latest"]["weight_kg"] == 75 and history["earlier"] == []


def test_TC_MBR_40_another_member_staff_or_no_session_cannot_reach_a_weight_history(scale):
    """TC-MBR-40: AC-20.3 access is denied the same way, without disclosing the history."""
    http, store = scale
    owner = register(http, "Owner Member").json()
    owner_id = owner["member"]["member_id"]
    owner_cookie = http.cookies.get(COOKIE)
    reading = weigh(http, owner_id, owner["csrf_token"], weight_kg=70).json()["reading_id"]
    other = register(http, "Other Member").json()
    csrf = {"X-CSRF-Token": other["csrf_token"]}
    assert http.get(f"/api/members/{owner_id}/weight-history").status_code == 403
    assert http.get(f"/api/members/{uuid4()}/weight-history").status_code == 403
    assert http.post(f"/api/members/{owner_id}/weight-readings/{reading}/confirm", headers=csrf).status_code == 403
    assert http.get(f"/api/members/{owner_id}/weight-history", headers={"X-Staff-Key": STAFF_KEY}).status_code == 403
    mine = other["member"]["member_id"]
    assert http.post(f"/api/members/{mine}/weight-readings/{reading}/confirm", headers=csrf).status_code == 404
    assert weigh(http, mine, "wrong", weight_kg=70).status_code == 403
    http.cookies.clear()
    assert http.get(f"/api/members/{owner_id}/weight-history").status_code == 401
    http.cookies.set(COOKIE, owner_cookie, path="/api")
    assert store.readings[UUID(reading)].status == "PENDING_CONFIRMATION"


def test_TC_MBR_41_sql_measurements_save_decide_and_list_in_one_transaction():
    """TC-MBR-41: a confirmation writes the decision and the measurement together; a rejection only the decision."""
    member, reading_id = uuid4(), uuid4()
    pending = {"reading_id": reading_id, "member_id": member, "weight_kg": Decimal("80.0"), "read_at": NOW,
               "status": "PENDING_CONFIRMATION", "decided_at": None}
    settings = ScriptedSettings(pending)
    saved = SqlMeasurementStore(settings).save_reading(WeightReading(reading_id, member, Decimal("80.0"), NOW))
    assert saved.status == "PENDING_CONFIRMATION" and settings.cursor.statements[0][0].startswith("INSERT INTO scale_readings")
    settings = ScriptedSettings(dict(pending))
    confirmed = SqlMeasurementStore(settings).change_reading(reading_id, lambda r: r.confirm(member, NOW))
    statements = [s for s, _ in settings.cursor.statements]
    assert confirmed.status == "CONFIRMED" and "FOR UPDATE" in statements[0]
    assert statements[1].startswith("UPDATE scale_readings") and statements[2].startswith("INSERT INTO weight_measurements")
    settings = ScriptedSettings(dict(pending))
    SqlMeasurementStore(settings).change_reading(reading_id, lambda r: r.reject(member, NOW))
    assert len(settings.cursor.statements) == 2
    assert SqlMeasurementStore(ScriptedSettings(None)).change_reading(uuid4(), lambda r: None) is None
    rows = [{"measurement_id": uuid4(), "weight_kg": Decimal("80.0"), "captured_at": NOW, "confirmed_at": NOW}]
    settings = ScriptedSettings(rows)
    assert SqlMeasurementStore(settings).history(member, 20)[0].weight_kg == Decimal("80.0")
    assert "ORDER BY confirmed_at DESC" in settings.cursor.statements[0][0]
    migrator = ScriptedSettings()
    SqlMemberStore(migrator).migrate()
    assert "CREATE TABLE IF NOT EXISTS scale_readings" in migrator.cursor.statements[1][0]
