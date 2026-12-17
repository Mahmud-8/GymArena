"""Unit tests for the face-recognition slice: withdraw agreement (US-22), enroll and identify.

Every test carries its test-case ID (TC-REC-<n>) in its name, continuing the
TC-REC-01..09 contract tests. Fakes stand in for PostgreSQL and Member Management;
SQL adapter tests use a scripted cursor.
"""
from __future__ import annotations

import io
import json
import urllib.error
from datetime import datetime, timezone
from uuid import uuid4

import psycopg
import pytest

from conftest import _load_service_module

MODULE = _load_service_module("recognition-service")

from application.recognition import RecognitionService  # noqa: E402
from domain.models import (  # noqa: E402
    AgreementRequired, Enrollment, FaceSample, Forbidden, NotAuthorized, NotEnrolled, PoorSample, ReferenceTampered,
    StoredReference, best_match, similarity,
)
from infrastructure.camera import SimulatedCamera  # noqa: E402
from infrastructure.cipher import ReferenceCipher  # noqa: E402
from infrastructure.clients import MemberServiceUnavailable, MemberSessionIntrospection  # noqa: E402
from infrastructure.repository import SqlRecognitionStore  # noqa: E402

NOW = datetime(2026, 12, 21, 10, tzinfo=timezone.utc)
CIPHER = ReferenceCipher(bytes.fromhex("33" * 32))


class MemoryStore:
    def __init__(self):
        self.enrollments, self.refs = {}, {}

    def enrollment(self, member_id):
        e = self.enrollments.get(member_id)
        return Enrollment(member_id, e[0], e[1], member_id in self.refs) if e else None

    def save_reference(self, member_id, embedding, quality, at):
        self.enrollments[member_id] = (at, None)
        self.refs[member_id] = CIPHER.seal(embedding)
        return self.enrollment(member_id)

    def withdraw(self, member_id, at):
        e = self.enrollments.get(member_id)
        if not e or e[1] is not None:
            return None
        self.enrollments[member_id] = (e[0], at)
        self.refs.pop(member_id, None)
        return self.enrollment(member_id)

    def references(self):
        return [StoredReference(uuid4(), m, CIPHER.open(r)) for m, r in self.refs.items()]


class FakeMembers:
    """Token -> member, as member-service's session introspection would answer."""

    def __init__(self):
        self.tokens = {}

    def confirmed_member(self, token):
        if token not in self.tokens:
            raise NotAuthorized
        return self.tokens[token]


@pytest.fixture
def world():
    members = FakeMembers()
    service = RecognitionService(MemoryStore(), members, SimulatedCamera(), clock=lambda: NOW)
    alice, bob = uuid4(), uuid4()
    members.tokens.update({"alice-token": alice, "bob-token": bob})
    return service, members, alice, bob


def test_TC_REC_10_the_simulated_camera_gives_close_captures_of_one_face_and_distant_others():
    camera = SimulatedCamera()
    a1, a2, b = camera.capture_face("alice"), camera.capture_face("alice"), camera.capture_face("bob")
    assert a1.embedding != a2.embedding and similarity(a1.embedding, a2.embedding) > 0.95
    assert similarity(a1.embedding, b.embedding) < 0.5
    assert camera.capture_face("blurry:alice").quality < 0.7
    with pytest.raises(ValueError):
        FaceSample((0.0,) * 3, 0.9)
    with pytest.raises(ValueError):
        FaceSample((0.0,) * 128, 1.5)
    assert similarity((0.0,) * 128, (0.0,) * 128) == 0.0


def test_TC_REC_11_enrollment_needs_agreement_and_a_clear_sample(world):
    service, _, alice, _ = world
    with pytest.raises(AgreementRequired):
        service.enroll("alice-token", alice, False, str(alice))
    with pytest.raises(PoorSample):
        service.enroll("alice-token", alice, True, "blurry:" + str(alice))
    enrollment = service.enroll("alice-token", alice, True, str(alice))
    assert enrollment.status == "ENROLLED" and service.status("alice-token", alice).agreed_at == NOW


def test_TC_REC_12_an_enrolled_face_is_suggested_and_a_stranger_is_not(world):
    service, _, alice, _ = world
    service.enroll("alice-token", alice, True, str(alice))
    suggestion = service.identify(str(alice))
    assert suggestion.member_id == alice and suggestion.confidence >= 0.85
    assert service.identify("someone-else") is None
    assert service.identify("blurry:" + str(alice)) is None


def test_TC_REC_13_withdrawal_removes_the_reference_and_stops_suggestions(world):
    """AC-22.1"""
    service, _, alice, _ = world
    service.enroll("alice-token", alice, True, str(alice))
    withdrawn = service.withdraw("alice-token", alice)
    assert withdrawn.status == "WITHDRAWN" and withdrawn.withdrawn_at == NOW
    assert service.identify(str(alice)) is None
    with pytest.raises(NotEnrolled):
        service.withdraw("alice-token", alice)
    assert service.enroll("alice-token", alice, True, str(alice)).status == "ENROLLED"   # may agree again


def test_TC_REC_14_another_member_or_no_session_cannot_withdraw(world):
    """AC-22.3"""
    service, _, alice, _ = world
    service.enroll("alice-token", alice, True, str(alice))
    with pytest.raises(Forbidden):
        service.withdraw("bob-token", alice)
    with pytest.raises(NotAuthorized):
        service.withdraw("forged", alice)
    assert service.status("alice-token", alice).status == "ENROLLED"
    assert service.identify(str(alice)).member_id == alice


def test_TC_REC_15_references_are_encrypted_and_tamper_evident():
    embedding = SimulatedCamera().capture_face("alice").embedding
    sealed = CIPHER.seal(embedding)
    assert CIPHER.seal(embedding) != sealed                       # a fresh nonce every time
    assert CIPHER.open(sealed) == pytest.approx(embedding, abs=1e-5)
    with pytest.raises(ReferenceTampered):
        CIPHER.open(sealed[:-1] + bytes([sealed[-1] ^ 1]))
    with pytest.raises(ValueError):
        ReferenceCipher(b"short")
    assert best_match(FaceSample(embedding, 0.9), []) is None


# --- HTTP API --------------------------------------------------------------------------------

@pytest.fixture
def api(monkeypatch, client, world):
    service, members, alice, bob = world
    for name in ("store", "members", "clock"):
        monkeypatch.setattr(MODULE.service, name, getattr(service, name))
    return client(MODULE.app), world


def test_TC_REC_16_http_enroll_identify_withdraw(api):
    http, (_, _, alice, _) = api
    auth = {"Authorization": "Bearer alice-token"}
    path = f"/api/recognition/enrollments/{alice}"
    assert http.get(path, headers=auth).json()["status"] == "NOT_ENROLLED"
    assert http.post(path, json={"agreed": True, "sample_label": str(alice)}, headers=auth).json()["status"] == "ENROLLED"
    found = http.post("/api/recognition/identifications", json={"sample_label": str(alice)}).json()
    assert found["suggested"] is True and found["member_id"] == str(alice)
    assert http.delete(path, headers=auth).json()["status"] == "WITHDRAWN"
    assert http.post("/api/recognition/identifications", json={"sample_label": str(alice)}).json() == {
        "suggested": False, "member_id": None, "confidence": None}


def test_TC_REC_17_http_errors_map_to_clear_statuses(api, monkeypatch):
    http, (service, _, alice, _) = api
    path = f"/api/recognition/enrollments/{alice}"
    assert http.delete(path).status_code == 401
    assert http.delete(path, headers={"Authorization": "Basic x"}).status_code == 401
    assert http.delete(path, headers={"Authorization": "Bearer bob-token"}).status_code == 403
    assert http.delete(path, headers={"Authorization": "Bearer alice-token"}).status_code == 404
    body = {"agreed": False, "sample_label": str(alice)}
    assert http.post(path, json=body, headers={"Authorization": "Bearer alice-token"}).status_code == 422

    def down(_token):
        raise MemberServiceUnavailable
    monkeypatch.setattr(service.members, "confirmed_member", down)
    assert http.get(path, headers={"Authorization": "Bearer alice-token"}).status_code == 503

    def broken():
        raise psycopg.OperationalError("down")
    monkeypatch.setattr(service.store, "references", broken)
    assert http.post("/api/recognition/identifications", json={"sample_label": "x"}).status_code == 503


# --- Adapters --------------------------------------------------------------------------------

def test_TC_REC_18_session_introspection_asks_member_service():
    member = uuid4()
    seen = []

    def opener(answer):
        def fake(request, timeout):
            seen.append(request.headers.get("Cookie"))
            if isinstance(answer, Exception):
                raise answer
            return io.BytesIO(json.dumps(answer).encode())
        return fake

    good = MemberSessionIntrospection("http://member/", opener({"member": {"member_id": str(member)}}))
    assert good.confirmed_member("abc.def") == member and seen == ["gymarena_member=abc.def"]
    for token in ("", "a;b", "a b"):
        with pytest.raises(NotAuthorized):
            good.confirmed_member(token)
    with pytest.raises(NotAuthorized):
        MemberSessionIntrospection("http://m", opener(urllib.error.HTTPError("u", 401, "x", {}, None))).confirmed_member("t")
    for failure in (urllib.error.HTTPError("u", 500, "x", {}, None), OSError("refused")):
        with pytest.raises(MemberServiceUnavailable):
            MemberSessionIntrospection("http://m", opener(failure)).confirmed_member("t")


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


def enrollment_row(member, withdrawn=None, has_reference=True):
    return {"member_id": member, "agreed_at": NOW, "withdrawn_at": withdrawn, "has_reference": has_reference}


def test_TC_REC_19_sql_withdrawal_revokes_contexts_and_deletes_the_reference_in_one_transaction():
    member = uuid4()
    cursor = ScriptedCursor([{"member_id": member}, enrollment_row(member, NOW, False)])
    result = SqlRecognitionStore(ScriptedSettings(cursor), CIPHER).withdraw(member, NOW)
    sql = [s for s, _ in cursor.statements]
    assert sql[0].endswith("FOR UPDATE") and sql[1].startswith("UPDATE identity_contexts SET revoked_at")
    assert sql[2].startswith("DELETE FROM face_references") and sql[3].startswith("UPDATE face_enrollments")
    assert result.status == "WITHDRAWN"
    assert SqlRecognitionStore(ScriptedSettings(ScriptedCursor([None])), CIPHER).withdraw(member, NOW) is None


def test_TC_REC_20_sql_enroll_status_and_references_round_trip_the_encrypted_embedding():
    member = uuid4()
    embedding = SimulatedCamera().capture_face("alice").embedding
    cursor = ScriptedCursor([enrollment_row(member)])
    assert SqlRecognitionStore(ScriptedSettings(cursor), CIPHER).save_reference(member, embedding, 0.93, NOW).status == "ENROLLED"
    sealed = cursor.statements[2][1][2]
    assert isinstance(sealed, bytes) and b"alice" not in sealed
    store = SqlRecognitionStore(ScriptedSettings(ScriptedCursor([[{"reference_id": uuid4(), "member_id": member,
                                                                    "encrypted_embedding": memoryview(sealed)}]])), CIPHER)
    assert store.references()[0].embedding == pytest.approx(embedding, abs=1e-5)
    assert SqlRecognitionStore(ScriptedSettings(ScriptedCursor([None])), CIPHER).enrollment(member) is None
    found = SqlRecognitionStore(ScriptedSettings(ScriptedCursor([enrollment_row(member, has_reference=False)])), CIPHER)
    assert found.enrollment(member).status == "AGREED"
