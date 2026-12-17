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


# --- US-32: comparable rankings, the shared board and the manager overview -------------------

import io  # noqa: E402
import json  # noqa: E402
import urllib.error  # noqa: E402
from uuid import UUID  # noqa: E402

from domain.models import NotAuthorized, Participation, Standing, Total, rank  # noqa: E402
from infrastructure.members import HttpRegistrationFeed, HttpStaffCheck, MembersUnavailable  # noqa: E402

A, B, C, D = (UUID(f"00000000-0000-4000-8000-00000000000{i}") for i in range(1, 5))


def test_TC_SCR_21_the_published_rule_ranks_by_points_and_ties_share_a_position():
    """AC-32.1 and the shared-board display rule: points high to low, ties share, member ID keeps the order."""
    standings = rank([Total(C, "Cara", 30), Total(B, "Badr", 45), Total(D, "Dina", 30), Total(A, "Adam", 10)])
    assert [(s.position, s.member_id) for s in standings] == [(1, B), (2, C), (2, D), (4, A)]
    assert rank([]) == []


class BoardStore(MemoryStore):
    """MemoryStore plus the US-32 reads; only ranked valid results are eligible, as in SqlScoringStore."""

    def __init__(self):
        super().__init__()
        self.names, self.version, self.cursor, self.eligible = {}, 0, 0, []

    def apply(self, o, receipt, fingerprint):
        result, applied = super().apply(o, receipt, fingerprint)
        if applied:
            for p in o.participants:
                self.names.setdefault(p.member_id, p.display_name)
                if o.ranked and o.valid:
                    self.eligible.append((p.member_id, o.exercise, o.challenge_level, receipt.points[p.member_id]))
            if o.ranked and o.valid:
                self.version += 1
        return result, applied

    def comparable_totals(self, exercise, level):
        totals = {}
        for member, ex, lv, delta in self.eligible:
            if (ex, lv) == (exercise, level):
                totals[member] = totals.get(member, 0) + delta
        return [Total(m, self.names[m], p) for m, p in totals.items()]

    def board(self):
        points = {m: 0 for m in self.names}
        for member, _ex, _lv, delta in self.eligible:
            points[member] += delta
        return self.version, [Total(m, self.names[m], p) for m, p in points.items()]

    def participation(self):
        return [Participation(m, n, sum(1 for e in self.eligible if e[0] == m), sum(e[3] for e in self.eligible if e[0] == m))
                for m, n in self.names.items()]

    def registration_cursor(self):
        return self.cursor

    def add_registrations(self, events, next_cursor):
        added = 0
        for e in events:
            if e["sequence"] > self.cursor and UUID(e["member_id"]) not in self.names:
                self.names[UUID(e["member_id"])] = e["display_name"]
                self.version += 1
                added += 1
        self.cursor = max(self.cursor, next_cursor)
        return added


class FakeFeed:
    def __init__(self, events=()):
        self.all = list(events)

    def events(self, after, limit):
        page = [e for e in self.all if e["sequence"] > after][:limit]
        return {"events": page, "next_cursor": page[-1]["sequence"] if page else after,
                "has_more": len([e for e in self.all if e["sequence"] > after]) > limit}


class FakeStaff:
    def is_staff(self, key):
        return key == "manager-key"


def registered(seq, member, name):
    return {"event_id": str(uuid4()), "member_id": str(member), "display_name": name, "sequence": seq}


def test_TC_SCR_22_only_ranked_valid_results_change_rankings_and_the_board():
    """AC-32.2, AC-32.7, AC-32.8, AC-32.9: practice, unfinished and repeated outcomes move nothing."""
    memory = BoardStore()
    service = ScoringService(memory)
    ahmed, hegazy = player("Ahmed", 15, 30_000, member=A), player("Hegazy", 9, member=B)
    duel = outcome(ahmed, hegazy)
    service.record(duel)
    version, board = service.board()
    assert version == 1 and [(s.display_name, s.points) for s in board] == [("Ahmed", 15), ("Hegazy", -3)]
    service.record(duel)                                                     # AC-32.9: duplicate
    service.record(outcome(player("Ahmed", 15, 20_000, member=A), ranked=False))           # AC-32.8: practice
    service.record(outcome(player("Hegazy", 15, 20_000, member=B), status="STOPPED"))      # AC-32.7
    assert service.board()[0] == 1 and service.board()[1] == board
    assert [(s.position, s.member_id, s.points) for s in service.rankings("SQUAT", 2)] == [(1, A, 15), (2, B, -3)]
    assert service.rankings("SQUAT", 3) == [] and service.rankings("JUMPING_JACK", 2) == []


def test_TC_SCR_23_registrations_add_one_zero_point_entry_and_managers_see_participation():
    """AC-32.4 and AC-32.3."""
    memory = BoardStore()
    feed = FakeFeed([registered(i, m, n) for i, (m, n) in enumerate([(C, "Cara"), (D, "Dina"), (A, "Adam")], 1)])
    service = ScoringService(memory, feed, FakeStaff())
    assert service.sync_registrations(batch=2) == 3 and memory.cursor == 3
    assert service.sync_registrations() == 0                                 # nothing new, nothing doubled
    version, board = service.board()
    assert version == 3 and {s.points for s in board} == {0} and {s.position for s in board} == {1}
    service.record(outcome(player("Adam", 15, 25_000, member=A)))
    members, standings = service.participation("manager-key")
    assert standings[0].member_id == A and {m.member_id: m.approved_attempts for m in members}[A] == 1
    for key in ("", "wrong"):
        with pytest.raises(NotAuthorized):
            service.participation(key)
    assert ScoringService(memory).sync_registrations() == 0                  # no feed key configured
    with pytest.raises(NotAuthorized):
        ScoringService(memory).participation("manager-key")


@pytest.fixture
def board_api(monkeypatch, client):
    memory = BoardStore()
    for name in ("apply", "receipt", "summary", "history", "leaderboard", "comparable_totals", "board",
                 "participation", "registration_cursor", "add_registrations"):
        monkeypatch.setattr(MODULE.store, name, getattr(memory, name))
    monkeypatch.setattr(MODULE.service, "feed", FakeFeed([registered(1, C, "Cara")]))
    monkeypatch.setattr(MODULE.service, "staff", FakeStaff())
    return client(MODULE.app), memory


def test_TC_SCR_24_http_rankings_board_participation_and_registration_sync(board_api, monkeypatch):
    http, memory = board_api
    assert http.post("/api/scoring/registrations/sync").json() == {"added": 1}
    assert http.get("/api/scoring/board").json() == {"version": 1, "standings": [
        {"position": 1, "member_id": str(C), "display_name": "Cara", "points": 0}]}
    a = {"member_id": str(A), "display_name": "Adam", "repetitions": 15, "target": 15, "completion_points": 15,
         "timeout_deduction": 3, "target_reached_after_ms": 30000}
    http.post("/api/scoring/outcomes", json={"session_id": str(uuid4()), "status": "VALID_COMPLETED", "ranked": True,
                                              "time_limit_reached": False, "winner_rule": "FIRST_TO_TARGET",
                                              "exercise": "SQUAT", "challenge_level": 2, "rule_version_id": str(RULE),
                                              "participants": [a]})
    assert http.get("/api/scoring/rankings?exercise=SQUAT&level=2").json()[0]["member_id"] == str(A)
    assert http.get("/api/scoring/rankings?exercise=SQUAT&level=0").status_code == 422
    assert http.get("/api/scoring/participation").status_code == 403
    assert http.get("/api/scoring/participation", headers={"X-Staff-Key": "wrong"}).status_code == 403
    overview = http.get("/api/scoring/participation", headers={"X-Staff-Key": "manager-key"}).json()
    assert {m["display_name"] for m in overview["members"]} == {"Cara", "Adam"} and overview["standings"][0]["points"] == 15

    def down(*_a):
        raise MembersUnavailable
    monkeypatch.setattr(MODULE.service.staff, "is_staff", down)
    assert http.get("/api/scoring/participation", headers={"X-Staff-Key": "x"}).status_code == 503


class Reply(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_TC_SCR_25_member_adapters_send_the_right_key_and_map_failures(tmp_path):
    seen = []

    def opener(answer):
        def fake(request, timeout):
            seen.append((request.full_url, dict(request.header_items())))
            if isinstance(answer, Exception):
                raise answer
            return Reply(json.dumps(answer).encode())
        return fake

    page = {"events": [], "next_cursor": 4, "has_more": False}
    assert HttpRegistrationFeed("http://member/", "k" * 64, opener(page)).events(4, 50) == page
    assert seen[-1][0] == "http://member/api/member-registrations?after=4&limit=50" and seen[-1][1]["X-feed-key"] == "k" * 64
    with pytest.raises(MembersUnavailable):
        HttpRegistrationFeed("http://m", "k", opener(OSError("refused"))).events(0, 1)
    key_file = tmp_path / "feed"
    key_file.write_text("f" * 64 + "\n", encoding="ascii")
    assert HttpRegistrationFeed.from_file("http://m", str(key_file)).key == "f" * 64
    assert HttpRegistrationFeed.from_file("http://m", None) is None
    assert HttpRegistrationFeed.from_file("http://m", str(tmp_path / "missing")) is None
    assert HttpStaffCheck("http://m", opener({"events": []})).is_staff("s") is True
    assert seen[-1][1]["X-staff-key"] == "s"
    for code, expected in ((401, False), (403, False)):
        error = urllib.error.HTTPError("http://m", code, "no", {}, io.BytesIO(b"{}"))
        assert HttpStaffCheck("http://m", opener(error)).is_staff("s") is expected
    for failure in (urllib.error.HTTPError("http://m", 500, "x", {}, io.BytesIO(b"{}")), OSError("refused")):
        with pytest.raises(MembersUnavailable):
            HttpStaffCheck("http://m", opener(failure)).is_staff("s")


def test_TC_SCR_26_sql_rankings_board_participation_and_registrations():
    rows = [{"member_id": A, "display_name": "Adam", "points": 15}]
    sql, cursor = store([rows])
    assert sql.comparable_totals("SQUAT", 2) == [Total(A, "Adam", 15)] and "leaderboard_eligible" in cursor.statements[0][0]
    sql, cursor = store([[{"version": 7, "member_id": A, "display_name": "Adam", "leaderboard_points": 15}]])
    assert sql.board() == (7, [Total(A, "Adam", 15)]) and "LEFT JOIN member_scores" in cursor.statements[0][0]
    assert store([[{"version": 0, "member_id": None, "display_name": None, "leaderboard_points": None}]])[0].board() == (0, [])
    sql, _ = store([[{"member_id": A, "display_name": "Adam", "approved_attempts": 2, "points": 30}]])
    assert sql.participation() == [Participation(A, "Adam", 2, 30)]
    assert store([{"last_sequence": 5}])[0].registration_cursor() == 5
    events = [registered(5, B, "Old"), registered(6, C, "Cara"), registered(7, D, "Dina")]
    sql, cursor = store([{"last_sequence": 5}, {"member_id": C}, {"version": 8}, None])
    assert sql.add_registrations(events, 7) == 1
    statements = [s for s, _ in cursor.statements]
    assert "FOR UPDATE" in statements[0] and sum(s.startswith("INSERT INTO member_scores") for s in statements) == 2
    assert any("'MEMBER_REGISTERED'" in s for s in statements) and "GREATEST(last_sequence" in statements[-1]
