"""Unit tests for the scoring slice: no duplicate scores and valid winners (US-30).

Every test carries its test-case ID (TC-SCR-<n>) in its name, continuing the
TC-SCR-01..09 contract tests. The HTTP tests use an in-memory store; the SQL
adapter tests use a scripted cursor.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4

import psycopg
import pytest

from conftest import _load_service_module

MODULE = _load_service_module("scoring-service")

from application.scoring import ScoringService  # noqa: E402
from domain.models import (  # noqa: E402
    ApprovedSummary, HistoryEntry, OutcomeConflict, ParticipantResult, Receipt, SessionOutcome, UnknownSession,
    compare, evaluate, points_for,
)
from infrastructure.repository import SqlScoringStore, reason  # noqa: E402

NOW = datetime(2026, 12, 22, 18, tzinfo=timezone.utc)
RULE = uuid4()


def player(name="Ahmed", reps=15, after=None, member=None):
    return ParticipantResult(member or uuid4(), name, reps, 15, 15, 3, after)


def outcome(*players, status="VALID_COMPLETED", rule="FIRST_TO_TARGET", ranked=True, timeout=True, session=None):
    return SessionOutcome(session or uuid4(), status, ranked, timeout, rule, "SQUAT", 2, RULE, tuple(players))


class MemoryStore:
    """In-memory IScoringStore with the same once-only rule as SqlScoringStore."""

    def __init__(self):
        self.receipts, self.fingerprints, self.balance, self.entries = {}, {}, {}, []

    def apply(self, o, receipt, fingerprint):
        if o.session_id in self.fingerprints:
            if self.fingerprints[o.session_id] != fingerprint:
                raise OutcomeConflict
            return self.receipts[o.session_id], False
        self.fingerprints[o.session_id], self.receipts[o.session_id] = fingerprint, receipt
        for p in o.participants:
            delta = receipt.points[p.member_id]
            self.balance[p.member_id] = self.balance.get(p.member_id, 0) + delta
            self.entries.append((p.member_id, HistoryEntry(o.session_id, o.status, o.exercise, o.challenge_level,
                                                           p.reached_target, delta, NOW)))
        return receipt, True

    def receipt(self, session_id):
        return self.receipts.get(session_id)

    def _mine(self, member_id):
        return [e for owner, e in self.entries if owner == member_id]

    def summary(self, member_id):
        valid = [e for e in self._mine(member_id) if e.status == "VALID_COMPLETED"]
        if not valid:
            return None
        wins = sum(self.receipts[e.session_id].winner_member_id == member_id for e in valid)
        return ApprovedSummary(len(valid), sum(e.delta for e in valid), wins, valid[-1].session_id, NOW)

    def history(self, member_id, exercise, limit):
        return [e for e in reversed(self._mine(member_id)) if e.exercise == exercise][:limit]

    def leaderboard(self, limit):
        return [{"member_id": m, "display_name": "x", "leaderboard_points": b, "position": 1}
                for m, b in self.balance.items()][:limit]


# --- domain ---------------------------------------------------------------------------------

def test_TC_SCR_10_points_follow_the_point_rule():
    o = outcome(player(reps=15, after=40_000), player(reps=9))
    assert [points_for(o, p) for p in o.participants] == [15, -3]
    assert points_for(replace(o, time_limit_reached=False), o.participants[1]) == 0
    assert points_for(replace(o, status="INCOMPLETE"), o.participants[0]) == 0


def test_TC_SCR_11_the_fixed_winner_rule_gives_a_winner_or_a_tie():
    """AC-30.2"""
    fast, slow = player("Fast", 15, 38_000), player("Slow", 15, 41_000)
    first = evaluate(outcome(fast, slow))
    assert first.result == "WINNER" and first.winner_member_id == fast.member_id
    tie = evaluate(outcome(player(reps=12), player(reps=12), rule="MOST_REPETITIONS"))
    assert tie.result == "TIE" and tie.winner_member_id is None
    most = evaluate(outcome(player(reps=12), player("B", 14), rule="MOST_REPETITIONS"))
    assert most.result == "WINNER" and most.points[most.winner_member_id] == -3
    assert compare("FIRST_TO_TARGET", player(reps=15), player(reps=3)) == 1
    assert compare("FIRST_TO_TARGET", player(reps=3), player(reps=3)) == 0
    assert evaluate(outcome(player())).result == "SOLO"


def test_TC_SCR_12_an_unfinished_competition_has_no_automatic_winner():
    """AC-30.3"""
    for status in ("INCOMPLETE", "STOPPED"):
        receipt = evaluate(outcome(player(after=30_000), player(reps=2), status=status))
        assert receipt.result == "NO_AUTOMATIC_WINNER" and receipt.winner_member_id is None
        assert set(receipt.points.values()) == {0}


def test_TC_SCR_13_outcomes_are_validated_and_fingerprinted():
    with pytest.raises(ValueError):
        player(reps=-1)
    with pytest.raises(ValueError):
        outcome(player(), status="DONE")
    with pytest.raises(ValueError):
        outcome()
    same = player()
    with pytest.raises(ValueError):
        outcome(same, same)
    o = outcome(player(after=1000))
    assert o.fingerprint() == replace(o).fingerprint() != replace(o, ranked=False).fingerprint()
    assert player(reps=15).target_reached_after_ms == 0


# --- use cases -------------------------------------------------------------------------------

def test_TC_SCR_14_a_redelivered_outcome_adds_no_second_adjustment():
    """AC-30.1"""
    store = MemoryStore()
    service = ScoringService(store)
    a, b = player("A", 15, 40_000), player("B", 10)
    o = outcome(a, b)
    first, applied = service.record(o)
    again, applied_again = service.record(o)
    assert applied and not applied_again and again == first
    assert store.balance == {a.member_id: 15, b.member_id: -3}
    with pytest.raises(OutcomeConflict):
        service.record(replace(o, time_limit_reached=False))
    assert service.result(o.session_id) == first
    with pytest.raises(UnknownSession):
        service.result(uuid4())


def test_TC_SCR_15_the_approved_summary_counts_only_valid_completed_outcomes():
    store = MemoryStore()
    service = ScoringService(store)
    member = uuid4()
    assert service.approved_summary(member) is None
    service.record(outcome(player("A", 2, member=member), player("B", 3), status="INCOMPLETE"))
    assert service.approved_summary(member) is None
    service.record(outcome(player("A", 15, 38_000, member=member), player("B", 15, 40_000)))
    summary = service.approved_summary(member)
    assert (summary.approved_sessions, summary.total_points, summary.wins) == (1, 15, 1)
    assert [e.status for e in service.history(member, "SQUAT")] == ["VALID_COMPLETED", "INCOMPLETE"]
    assert len(service.leaderboard()) == 3


# --- HTTP API --------------------------------------------------------------------------------

@pytest.fixture
def api(monkeypatch, client):
    memory = MemoryStore()
    for name in ("apply", "receipt", "summary", "history", "leaderboard"):
        monkeypatch.setattr(MODULE.store, name, getattr(memory, name))
    return client(MODULE.app), memory


def body(session=None, status="VALID_COMPLETED", a=None, b=None):
    a, b = a or str(uuid4()), b or str(uuid4())
    return {"session_id": session or str(uuid4()), "status": status, "ranked": True, "time_limit_reached": True,
            "winner_rule": "FIRST_TO_TARGET", "exercise": "SQUAT", "challenge_level": 2, "rule_version_id": str(RULE),
            "participants": [
                {"member_id": a, "display_name": "Ahmed", "repetitions": 15, "target": 15, "completion_points": 15,
                 "timeout_deduction": 3, "target_reached_after_ms": 41000},
                {"member_id": b, "display_name": "Hegazy", "repetitions": 15, "target": 15, "completion_points": 15,
                 "timeout_deduction": 3, "target_reached_after_ms": 38000}]}


def test_TC_SCR_16_http_scores_once_and_reports_the_winner(api):
    http, memory = api
    payload = body()
    first = http.post("/api/scoring/outcomes", json=payload)
    assert first.status_code == 201 and first.json()["applied"] is True
    assert first.json()["winner_member_id"] == payload["participants"][1]["member_id"]
    again = http.post("/api/scoring/outcomes", json=payload)
    assert again.status_code == 200 and again.json()["applied"] is False
    assert http.get(f"/api/scoring/sessions/{payload['session_id']}").json()["result"] == "WINNER"
    member = payload["participants"][1]["member_id"]
    summary = http.get(f"/api/scoring/members/{member}/approved-summary").json()
    assert summary["approved_sessions"] == 1 and summary["wins"] == 1
    assert http.get(f"/api/scoring/members/{member}/history?exercise=SQUAT").json()[0]["reached_target"] is True
    assert len(http.get("/api/scoring/leaderboard").json()) == 2
    assert "gymarena_scored_outcomes_total" in http.get("/metrics").text


def test_TC_SCR_17_http_errors_and_the_no_session_summary(api, monkeypatch):
    http, _ = api
    missing = http.get(f"/api/scoring/members/{uuid4()}/approved-summary")
    assert missing.status_code == 404 and "does not mean the member was absent" in missing.json()["detail"]
    assert http.get(f"/api/scoring/sessions/{uuid4()}").status_code == 404
    payload = body()
    http.post("/api/scoring/outcomes", json=payload)
    changed = {**payload, "status": "INCOMPLETE"}
    assert http.post("/api/scoring/outcomes", json=changed).status_code == 409
    same = str(uuid4())
    assert http.post("/api/scoring/outcomes", json=body(a=same, b=same)).status_code == 422
    assert http.post("/api/scoring/outcomes", json={**payload, "participants": []}).status_code == 422

    def broken(*_a):
        raise psycopg.OperationalError("down")
    monkeypatch.setattr(MODULE.store, "leaderboard", broken)
    assert http.get("/api/scoring/leaderboard").status_code == 503


# --- SQL adapter -----------------------------------------------------------------------------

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


def store(rows):
    cursor = ScriptedCursor(rows)
    return SqlScoringStore(ScriptedSettings(cursor)), cursor


def test_TC_SCR_18_sql_first_delivery_writes_entries_balances_and_one_leaderboard_event():
    a, b = player("A", 15, 38_000), player("B", 9)
    o = outcome(a, b)
    receipt = evaluate(o)
    sql_store, cursor = store([None, {"version": 7}])
    assert sql_store.apply(o, receipt, "fp") == (receipt, True)
    sql = [s for s, _ in cursor.statements]
    assert "pg_advisory_xact_lock" in sql[0] and sum(s.startswith("INSERT INTO score_entries") for s in sql) == 2
    reasons = [p[4] for s, p in cursor.statements if s.startswith("INSERT INTO score_entries")]
    assert reasons == ["TARGET_REACHED", "TIMEOUT_DEDUCTION"]
    assert sum(s.startswith("INSERT INTO leaderboard_outbox_members") for s in sql) == 2
    unranked, cursor = store([None])
    unranked.apply(replace(o, status="STOPPED"), evaluate(replace(o, status="STOPPED")), "fp2")
    assert not any("leaderboard_outbox" in s for s, _ in cursor.statements)
    assert reason(o, b, 0) == "NO_POINTS"


def test_TC_SCR_19_sql_redelivery_returns_the_stored_receipt_and_a_changed_outcome_conflicts():
    o = outcome(player("A", 15, 38_000), player("B", 15, 40_000))
    rows = [{"session_id": o.session_id, "outcome_status": "VALID_COMPLETED", "ranked": True, "is_tie": False,
             "winner_member_id": o.participants[0].member_id, "member_id": p.member_id, "delta": 15}
            for p in o.participants]
    sql_store, cursor = store([{"outcome_fingerprint": "fp"}, rows])
    receipt, applied = sql_store.apply(o, evaluate(o), "fp")
    assert not applied and receipt.result == "WINNER" and len(cursor.statements) == 3
    with pytest.raises(OutcomeConflict):
        store([{"outcome_fingerprint": "other"}])[0].apply(o, evaluate(o), "fp")
    tie = [{**r, "is_tie": True, "winner_member_id": None} for r in rows]
    assert store([tie])[0].receipt(o.session_id).result == "TIE"
    assert store([[{**rows[0], "outcome_status": "INCOMPLETE"}]])[0].receipt(o.session_id).result == "NO_AUTOMATIC_WINNER"
    assert store([[rows[0]]])[0].receipt(o.session_id).result == "SOLO"
    assert store([[]])[0].receipt(o.session_id) is None


def test_TC_SCR_20_sql_summary_history_and_leaderboard_reads():
    member, session = uuid4(), uuid4()
    summary_store, _ = store([{"sessions": 2, "points": 30, "wins": 1}, {"session_id": session, "created_at": NOW}])
    assert summary_store.summary(member) == ApprovedSummary(2, 30, 1, session, NOW)
    assert store([{"sessions": 0, "points": 0, "wins": 0}])[0].summary(member) is None
    entry = {"session_id": session, "status": "VALID_COMPLETED", "exercise": "SQUAT", "challenge_level": 2,
             "reached_target": True, "delta": 15, "created_at": NOW}
    assert store([[entry]])[0].history(member, "SQUAT", 5)[0].reached_target is True
    assert store([[{"position": 1}]])[0].leaderboard(5) == [{"position": 1}]
    assert isinstance(Receipt, type)
