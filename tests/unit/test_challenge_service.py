"""Unit tests for the challenge slice: assign and adapt the next approved challenge (US-27).

Every test carries its test-case ID (TC-CHL-<n>) in its name, continuing the
TC-CHL-01..09 contract tests. Fakes stand in for PostgreSQL and Score Management;
SQL adapter tests use a scripted cursor.
"""
from __future__ import annotations

import io
import json
from datetime import datetime, timezone
from uuid import uuid4

import psycopg
import pytest

from conftest import _load_service_module

MODULE = _load_service_module("challenge-service")

from application.challenges import ChallengeService  # noqa: E402
from domain.models import (  # noqa: E402
    Assignment, LevelApproval, NoApprovedLevel, NoApprovedRule, Result, RuleVersion, adapt,
)
from infrastructure.clients import HttpApprovedHistory, ScoringUnavailable  # noqa: E402
from infrastructure.repository import SqlChallengeStore  # noqa: E402

NOW = datetime(2026, 12, 22, 9, tzinfo=timezone.utc)
RULES = {level: RuleVersion(uuid4(), "SQUAT", level, 5 + 5 * level, 60000, 5 * level, level, "FIRST_TO_TARGET")
         for level in (1, 2, 3)}


def approval(level=2, member=None):
    return LevelApproval(uuid4(), member or uuid4(), "SQUAT", level, NOW)


def result(status="VALID_COMPLETED", level=2, reached=True):
    return Result(uuid4(), status, level, reached)


class MemoryStore:
    def __init__(self, rules=RULES):
        self.rules, self.approvals, self.assignments = dict(rules), {}, []

    def approved_rules(self, exercise):
        return self.rules

    def record_assessment(self, member_id, exercise, observed, active_ms, trainer_id, level):
        self.approvals[(member_id, exercise)] = LevelApproval(uuid4(), member_id, exercise, level, NOW)
        return self.approvals[(member_id, exercise)]

    def current_approval(self, member_id, exercise):
        return self.approvals.get((member_id, exercise))

    def last_assignment(self, member_id, exercise):
        mine = [a for a in self.assignments if a.member_id == member_id]
        return mine[-1] if mine else None

    def save_assignment(self, assignment):
        self.assignments.append(assignment)
        return assignment


class FakeHistory:
    def __init__(self):
        self.rows = []

    def results(self, member_id, exercise):
        return self.rows


@pytest.fixture
def world():
    store, history = MemoryStore(), FakeHistory()
    service = ChallengeService(store, history)
    member = uuid4()
    service.assess(member, "SQUAT", 14, 60000, uuid4(), 2)
    return service, store, history, member


# --- domain ---------------------------------------------------------------------------------

def test_TC_CHL_10_two_valid_results_that_reach_the_target_step_up_one_level():
    adaptation = adapt(approval(2), 2, [result(), result()], set(RULES))
    assert (adaptation.level, adaptation.direction) == (3, "UP")
    down = adapt(approval(2), 2, [result(reached=False), result(reached=False)], set(RULES))
    assert (down.level, down.direction) == (1, "DOWN")
    mixed = adapt(approval(2), 2, [result(), result(reached=False)], set(RULES))
    assert mixed.direction == "NONE" and "mixed" in mixed.reason


def test_TC_CHL_11_adaptation_stays_within_trainer_approved_bounds():
    """AC-27.2"""
    beyond = adapt(approval(2), 3, [result(level=3), result(level=3)], {1, 2, 3, 4})
    assert beyond.level == 3 and "outside the trainer-approved bounds" in beyond.reason
    no_rule = adapt(approval(3), 3, [result(level=3), result(level=3)], {1, 2, 3})
    assert no_rule.level == 3 and no_rule.direction == "NONE"
    floor = adapt(approval(1), 1, [result(level=1, reached=False)] * 2, {1, 2, 3})
    assert floor.level == 1


def test_TC_CHL_12_unfinished_or_faulted_attempts_never_change_the_target():
    """AC-27.3"""
    history = [result("INCOMPLETE"), result("STOPPED"), result("INCOMPLETE", reached=False)]
    adaptation = adapt(approval(2), 2, history, set(RULES))
    assert (adaptation.level, adaptation.direction) == (2, "NONE") and "Not enough" in adaptation.reason
    other_level = adapt(approval(2), 2, [result(level=1), result(level=1)], set(RULES))
    assert other_level.direction == "NONE"


# --- use cases -------------------------------------------------------------------------------

def test_TC_CHL_13_the_next_challenge_is_the_approved_target_for_the_confirmed_level(world):
    """AC-27.1"""
    service, store, history, member = world
    assignment = service.next_challenge(member, "SQUAT")
    assert assignment.rule == RULES[2] and assignment.adaptation.direction == "NONE"
    assert assignment.basis_approval_id == store.current_approval(member, "SQUAT").approval_id
    with pytest.raises(NoApprovedLevel):
        service.next_challenge(uuid4(), "SQUAT")
    with pytest.raises(NoApprovedRule):
        service.assess(member, "SQUAT", 30, 60000, uuid4(), 9)
    assert [r.level for r in service.rules("SQUAT")] == [1, 2, 3]


def test_TC_CHL_14_approved_progress_adapts_and_later_requests_continue_from_there(world):
    service, store, history, member = world
    history.rows = [result(), result()]
    up = service.next_challenge(member, "SQUAT")
    assert up.rule.level == 3 and up.adaptation.direction == "UP"
    again = service.next_challenge(member, "SQUAT")                   # no results at level 3 yet
    assert again.rule.level == 3 and again.adaptation.direction == "NONE"
    service.assess(member, "SQUAT", 9, 60000, uuid4(), 1)            # a new trainer approval resets the basis
    history.rows = []
    assert service.next_challenge(member, "SQUAT").rule.level == 1


def test_TC_CHL_15_a_missing_rule_after_adaptation_is_reported(world):
    service, store, history, member = world
    store.rules = {2: RULES[2]}
    history.rows = [result(), result()]
    assert service.next_challenge(member, "SQUAT").rule.level == 2
    store.rules = {}
    with pytest.raises(NoApprovedRule):
        service.next_challenge(member, "SQUAT")


# --- HTTP API --------------------------------------------------------------------------------

@pytest.fixture
def api(monkeypatch, client):
    store, history = MemoryStore(), FakeHistory()
    monkeypatch.setattr(MODULE.service, "store", store)
    monkeypatch.setattr(MODULE.service, "history", history)
    return client(MODULE.app), store, history


def test_TC_CHL_16_http_assess_then_get_the_next_challenge(api):
    http, store, history = api
    member = uuid4()
    assert len(http.get("/api/challenges/rules?exercise=SQUAT").json()) == 3
    approved = http.post(f"/api/challenges/members/{member}/assessments", json={
        "exercise": "SQUAT", "observed_repetitions": 14, "active_ms": 60000, "trainer_id": str(uuid4()), "approved_level": 2})
    assert approved.status_code == 201 and approved.json()["approved_level"] == 2
    history.rows = [result(), result()]
    nxt = http.post(f"/api/challenges/members/{member}/next", json={"exercise": "SQUAT"}).json()
    assert nxt["rule"]["level"] == 3 and nxt["adaptation"] == "UP" and nxt["approved_level"] == 2


def test_TC_CHL_17_http_errors_map_to_clear_statuses(api, monkeypatch):
    http, store, history = api
    member = uuid4()
    assert http.post(f"/api/challenges/members/{member}/next", json={"exercise": "SQUAT"}).status_code == 409
    bad = {"exercise": "SQUAT", "observed_repetitions": 1, "active_ms": 1, "trainer_id": str(uuid4()), "approved_level": 7}
    assert http.post(f"/api/challenges/members/{member}/assessments", json=bad).status_code == 422
    assert http.get("/api/challenges/rules?exercise=PUSH_UP").status_code == 422
    http.post(f"/api/challenges/members/{member}/assessments", json={**bad, "approved_level": 1})

    def down(*_a):
        raise ScoringUnavailable
    monkeypatch.setattr(history, "results", down)
    assert http.post(f"/api/challenges/members/{member}/next", json={"exercise": "SQUAT"}).status_code == 503

    def broken(*_a):
        raise psycopg.OperationalError("down")
    monkeypatch.setattr(store, "approved_rules", broken)
    assert http.get("/api/challenges/rules?exercise=SQUAT").status_code == 503


# --- Adapters --------------------------------------------------------------------------------

def test_TC_CHL_18_the_scoring_history_reader_maps_results_and_failures():
    session = uuid4()
    rows = [{"session_id": str(session), "status": "VALID_COMPLETED", "challenge_level": 2, "reached_target": True}]
    seen = []

    def opener(url, timeout):
        seen.append(url)
        return io.BytesIO(json.dumps(rows).encode())

    member = uuid4()
    results = HttpApprovedHistory("http://scoring/", opener).results(member, "SQUAT")
    assert results == [Result(session, "VALID_COMPLETED", 2, True)]
    assert seen == [f"http://scoring/api/scoring/members/{member}/history?exercise=SQUAT&limit=10"]

    def refused(url, timeout):
        raise OSError("refused")
    with pytest.raises(ScoringUnavailable):
        HttpApprovedHistory("http://scoring", refused).results(member, "SQUAT")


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


def sql(rows):
    cursor = ScriptedCursor(rows)
    return SqlChallengeStore(ScriptedSettings(cursor)), cursor


def rule_row(level=2):
    r = RULES[level]
    return {"rule_version_id": r.rule_version_id, "exercise": "SQUAT", "level": level, "target_repetitions": r.target_repetitions,
            "active_limit_ms": 60000, "reward_points": r.reward_points, "timeout_deduction": r.timeout_deduction,
            "winner_rule": "FIRST_TO_TARGET"}


def test_TC_CHL_19_sql_assessment_writes_assessment_approval_and_current_level():
    member = uuid4()
    store, cursor = sql([{"approved_at": NOW}])
    approved = store.record_assessment(member, "SQUAT", 14, 60000, uuid4(), 2)
    statements = [s for s, _ in cursor.statements]
    assert statements[0].startswith("INSERT INTO assessments") and statements[1].startswith("INSERT INTO level_approvals")
    assert "ON CONFLICT (member_id, exercise) DO UPDATE" in statements[2] and approved.approved_level == 2
    found, _ = sql([{"approval_id": approved.approval_id, "member_id": member, "exercise": "SQUAT",
                     "approved_level": 2, "approved_at": NOW}])
    assert found.current_approval(member, "SQUAT").approved_level == 2
    assert sql([None])[0].current_approval(member, "SQUAT") is None


def test_TC_CHL_20_sql_rules_assignments_and_migration():
    rules, cursor = sql([[rule_row(1), rule_row(2)]])
    assert sorted(rules.approved_rules("SQUAT")) == [1, 2] and "DISTINCT ON (r.level)" in cursor.statements[0][0]
    member, basis = uuid4(), uuid4()
    previous, _ = sql([{**rule_row(3), "assignment_id": uuid4(), "member_id": member, "basis_approval_id": basis,
                        "assigned_at": NOW}])
    assert previous.last_assignment(member, "SQUAT").rule.level == 3
    assert sql([None])[0].last_assignment(member, "SQUAT") is None
    saver, cursor = sql([{"assigned_at": NOW}])
    saved = saver.save_assignment(Assignment(uuid4(), member, RULES[2], basis, adapt(approval(), 2, [], set(RULES))))
    assert saved.assigned_at == NOW and cursor.statements[0][1][3] == RULES[2].rule_version_id
    migrator, cursor = sql([])
    migrator.migrate()
    assert "challenge_rule_versions" in cursor.statements[1][0]
