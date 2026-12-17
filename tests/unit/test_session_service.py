"""Unit tests for the session slice: solo and 1v1 attempts with a common active timer (US-09 to US-12).

Every test carries its test-case ID (TC-SES-<n>) in its name, continuing the
TC-SES-01..09 contract tests. Fakes stand in for PostgreSQL, Challenge Management,
Exercise Tracking and Score Management; SQL adapter tests use a scripted cursor.
"""
from __future__ import annotations

import copy
import io
import json
import urllib.error
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import psycopg
import pytest

from conftest import _load_service_module

MODULE = _load_service_module("session-service")

from application.sessions import Entrant, ScoringUnavailable, SessionService, TrackingSnapshot  # noqa: E402
from domain.models import (  # noqa: E402
    InvalidSession, Participant, RuleSnapshot, Session, UnknownSession, WrongState, fingerprint,
)
from infrastructure.clients import (  # noqa: E402
    DependencyRefused, DependencyUnavailable, HttpChallenge, HttpScoring, HttpTracking,
)
from infrastructure.repository import SqlSessionStore  # noqa: E402

T0 = datetime(2026, 12, 22, 9, tzinfo=timezone.utc)
RULE = RuleSnapshot(UUID("c4a11e00-0001-4000-8000-000000000002"), "SQUAT", 2, 3, 60000, 15, 3, "FIRST_TO_TARGET")
OTHER = RuleSnapshot(UUID("c4a11e00-0001-4000-8000-000000000003"), "SQUAT", 3, 20, 60000, 20, 4, "FIRST_TO_TARGET")
AHMED, HEGAZY = uuid4(), uuid4()


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def duel(ranked=True) -> Session:
    return Session.create(uuid4(), "LOCAL_1V1", ranked, [Participant(AHMED, "Ahmed", 1, uuid4()),
                                                         Participant(HEGAZY, "Hegazy", 2, uuid4())], [RULE, RULE])


# --- Domain: US-09 to US-12 -------------------------------------------------------------------

def test_TC_SES_10_solo_and_1v1_need_confirmed_distinct_members_on_one_rule_version():
    solo = Session.create(uuid4(), "SOLO", False, [Participant(AHMED, "Ahmed", 1, uuid4())], [RULE])
    assert solo.status == "CREATED" and solo.rule == RULE and len(solo.participants) == 1      # AC-09.1
    pair = duel()
    assert [p.position for p in pair.participants] == [1, 2] and pair.ranked                   # AC-09.2
    with pytest.raises(InvalidSession, match="different members"):                             # AC-09.4
        Session.create(uuid4(), "LOCAL_1V1", True, [Participant(AHMED, "A", 1, uuid4()),
                                                     Participant(AHMED, "A", 2, uuid4())], [RULE, RULE])
    with pytest.raises(InvalidSession, match="same approved rule version"):
        Session.create(uuid4(), "LOCAL_1V1", True, [Participant(AHMED, "A", 1, uuid4()),
                                                     Participant(HEGAZY, "H", 2, uuid4())], [RULE, OTHER])
    with pytest.raises(InvalidSession, match="exactly 1"):
        Session.create(uuid4(), "SOLO", True, [Participant(AHMED, "A", 1, uuid4()),
                                               Participant(HEGAZY, "H", 2, uuid4())], [RULE, RULE])
    with pytest.raises(InvalidSession, match="different floor position"):
        Session.create(uuid4(), "LOCAL_1V1", True, [Participant(AHMED, "A", 1, uuid4()),
                                                     Participant(HEGAZY, "H", 1, uuid4())], [RULE, RULE])
    with pytest.raises(InvalidSession, match="Mode"):
        Session.create(uuid4(), "TEAM", True, [Participant(AHMED, "A", 1, uuid4())], [RULE])


def test_TC_SES_11_start_needs_every_position_reliable_and_runs_one_common_timer():
    session = duel()
    with pytest.raises(WrongState, match="tracked reliably"):                                  # AC-10.1
        session.start(False, at(0))
    session.start(True, at(0))
    assert session.status == "ACTIVE" and session.active_ms(at(12)) == 12000                   # AC-10.2
    with pytest.raises(WrongState, match="Cannot start"):
        session.start(True, at(1))


def test_TC_SES_12_a_pause_stops_the_common_timer_and_resume_needs_confirmed_assignments():
    session = duel()
    session.start(True, at(0))
    session.pause("TRACKING_LOST", 2, at(10))                                                  # AC-11.1
    assert session.status == "PAUSED" and session.interruptions[0].member_id == HEGAZY
    assert session.active_ms(at(500)) == 10000                                                 # AC-11.2
    with pytest.raises(WrongState, match="Confirm which member"):                              # AC-11.3
        session.resume(True, False, at(20))
    with pytest.raises(WrongState, match="not reliable"):
        session.resume(False, True, at(20))
    session.resume(True, True, at(30))
    assert session.status == "ACTIVE" and session.active_ms(at(35)) == 15000
    assert session.interruptions[0].resolved_at == at(30)
    with pytest.raises(InvalidSession, match="Pause reason"):
        session.pause("BORED", None, at(36))
    with pytest.raises(InvalidSession, match="position 3"):
        session.participant(3)


def test_TC_SES_13_a_valid_outcome_needs_all_targets_or_the_common_limit():
    session = duel()
    session.start(True, at(0))
    session.observe({1: 3, 2: 1}, at(20))
    assert session.participants[0].reached_after_ms == 20000 and session.participants[1].reached_after_ms is None
    with pytest.raises(WrongState, match="not all reached"):                                   # AC-10.3
        session.finish(at(30))
    session.observe({1: 2, 2: 3}, at(41))                                                      # counts never go back
    assert [p.accepted_count for p in session.participants] == [3, 3]
    session.finish(at(42))
    assert session.status == "VALID_COMPLETED" and not session.time_limit_reached and session.active_elapsed_ms == 42000
    timed = duel()
    timed.start(True, at(0))
    timed.observe({1: 3}, at(10))
    timed.finish(at(75))
    assert timed.time_limit_reached and timed.active_elapsed_ms == 60000                       # capped at the limit
    timed.observe({1: 9}, at(80))
    assert timed.participants[0].accepted_count == 3                                           # closed: ignored


def test_TC_SES_14_discomfort_unresolved_tracking_and_restarts_close_with_an_explicit_status():
    stopped = duel()
    stopped.start(True, at(0))
    stopped.stop_for_discomfort("TRAINER", 1, at(15))                                         # AC-12.1
    assert stopped.status == "STOPPED" and stopped.last_reason() == "DISCOMFORT" and stopped.stop_reported_by == "TRAINER"
    assert stopped.interruptions[-1].member_id == AHMED
    unresolved = duel()
    unresolved.start(True, at(0))
    unresolved.pause("POSITION_SWAP_UNCERTAIN", None, at(5))
    with pytest.raises(InvalidSession, match="Close reason"):
        unresolved.close_unresolved("NOPE", at(6))
    unresolved.close_unresolved("IDENTITY_UNRESOLVED", at(9))                                  # AC-12.2
    assert unresolved.status == "INCOMPLETE" and all(i.resolved_at for i in unresolved.interruptions)
    restarted = duel()
    restarted.start(True, at(0))
    restarted.interrupt_by_restart(at(25))                                                     # AC-12.3
    assert restarted.status == "INCOMPLETE" and restarted.active_elapsed_ms == 25000
    assert restarted.last_reason() == "APPLICATION_RESTART"
    with pytest.raises(WrongState):
        duel().interrupt_by_restart(at(1))
    with pytest.raises(WrongState):
        duel().close_unresolved("TRACKING_UNRESOLVED", at(1))


def test_TC_SES_15_the_outcome_is_the_body_scoring_receives_and_exists_only_once_closed():
    session = duel()
    with pytest.raises(WrongState, match="once the session is closed"):
        session.outcome()
    session.start(True, at(0))
    session.observe({1: 3, 2: 2}, at(30))
    session.finish(at(60))
    body = session.outcome()
    assert body["status"] == "VALID_COMPLETED" and body["time_limit_reached"] and body["rule_version_id"] == str(RULE.rule_version_id)
    assert [(p["repetitions"], p["target_reached_after_ms"]) for p in body["participants"]] == [(3, 30000), (2, None)]
    assert fingerprint(body) == fingerprint(json.loads(json.dumps(body)))


# --- Application with fakes -------------------------------------------------------------------

class MemoryStore:
    def __init__(self):
        self.rows, self.scored = {}, {}

    def create(self, session):
        session.created_at = T0
        self.rows[session.session_id] = copy.deepcopy(session)
        return copy.deepcopy(session)

    def change(self, session_id, decide):
        if session_id not in self.rows:
            raise UnknownSession
        working = copy.deepcopy(self.rows[session_id])          # a failed step leaves the stored row untouched
        decide(working)
        working.version += 1
        self.rows[session_id] = copy.deepcopy(working)
        if working.status in ("VALID_COMPLETED", "STOPPED", "INCOMPLETE"):
            self.scored.setdefault(session_id, None)
        return working

    def get(self, session_id):
        return copy.deepcopy(self.rows.get(session_id))

    def live_ids(self):
        return [k for k, s in self.rows.items() if s.status in ("ACTIVE", "PAUSED")]

    def unscored(self):
        return [k for k, v in self.scored.items() if v is None]

    def score_state(self, session_id):
        if session_id not in self.scored:
            return None
        return {"scored": self.scored[session_id] is not None, "score_result": self.scored[session_id]}

    def mark_scored(self, session_id, result):
        self.scored[session_id] = result


class FakeChallenge:
    def __init__(self):
        self.rules = {AHMED: RULE, HEGAZY: RULE}
        self.calls = []

    def next_challenge(self, member_id, exercise):
        self.calls.append((member_id, exercise))
        return uuid4(), self.rules[member_id]


class FakeTracking:
    def __init__(self):
        self.streams, self.calls = {}, []

    def assign(self, session_id, position, member_id, exercise):
        self.streams.setdefault(session_id, {})[position] = {"count": 0, "reliable": True}

    def snapshot(self, session_id):
        streams = self.streams[session_id]
        return TrackingSnapshot(all(s["reliable"] for s in streams.values()),
                                {p: s["count"] for p, s in streams.items()},
                                tuple(p for p, s in streams.items() if not s["reliable"]))

    def pause(self, session_id):
        self.streams[session_id]                                # an unknown session fails like the real service
        self.calls.append(("pause", session_id))

    def resume(self, session_id):
        self.calls.append(("resume", session_id))


class FakeScoring:
    def __init__(self):
        self.received, self.down = [], False

    def record(self, outcome):
        if self.down:
            raise ScoringUnavailable
        self.received.append(outcome)
        return {"result": "NO_AUTOMATIC_WINNER" if outcome["status"] != "VALID_COMPLETED" else "WINNER"}


@pytest.fixture
def world():
    clock = [T0]
    store, challenge, tracking, scoring, closed = MemoryStore(), FakeChallenge(), FakeTracking(), FakeScoring(), []
    service = SessionService(store, challenge, tracking, scoring, lambda: clock[0], closed.append)
    return service, store, challenge, tracking, scoring, clock, closed


def entrants():
    return [Entrant(AHMED, "Ahmed", 1), Entrant(HEGAZY, "Hegazy", 2)]


def test_TC_SES_16_create_copies_each_members_next_approved_rule_and_assigns_tracking(world):
    service, store, challenge, tracking, *_ = world
    session = service.create("LOCAL_1V1", True, "SQUAT", entrants())
    assert challenge.calls == [(AHMED, "SQUAT"), (HEGAZY, "SQUAT")] and session.rule == RULE
    assert set(tracking.streams[session.session_id]) == {1, 2}
    challenge.rules[AHMED] = OTHER                                                              # AC-09.3
    assert service.get(session.session_id).rule.target_repetitions == 3
    with pytest.raises(InvalidSession):                                                         # AC-09.4, no calls made
        service.create("LOCAL_1V1", True, "SQUAT", [Entrant(AHMED, "A", 1), Entrant(AHMED, "A", 2)])
    assert len(challenge.calls) == 2
    with pytest.raises(InvalidSession, match="same approved rule version"):
        service.create("LOCAL_1V1", True, "SQUAT", entrants())
    with pytest.raises(UnknownSession):
        service.get(uuid4())


def test_TC_SES_17_progress_pauses_on_lost_tracking_and_closes_when_all_targets_are_reached(world):
    service, store, challenge, tracking, scoring, clock, closed = world
    sid = service.create("LOCAL_1V1", True, "SQUAT", entrants()).session_id
    tracking.streams[sid][2]["reliable"] = False
    with pytest.raises(WrongState):                                                             # AC-10.1
        service.start(sid)
    assert store.rows[sid].status == "CREATED"
    tracking.streams[sid][2]["reliable"] = True
    assert service.start(sid).status == "ACTIVE" and tracking.calls[-1] == ("resume", sid)
    clock[0] = at(10)
    tracking.streams[sid][1].update(count=2, reliable=False)
    paused = service.progress(sid)                                                              # AC-11.1
    assert paused.status == "PAUSED" and paused.interruptions[0].member_id == AHMED and tracking.calls[-1] == ("pause", sid)
    assert service.progress(sid).status == "PAUSED"                                             # nothing while paused
    clock[0] = at(300)
    with pytest.raises(WrongState):
        service.resume(sid, True)                                                               # tracking still lost
    tracking.streams[sid][1]["reliable"] = True
    with pytest.raises(WrongState):
        service.resume(sid, False)                                                              # AC-11.3
    resumed = service.resume(sid, True)
    assert resumed.status == "ACTIVE" and resumed.active_ms(at(300)) == 10000                   # AC-11.2
    clock[0] = at(310)
    tracking.streams[sid][1]["count"] = 3
    assert service.progress(sid).status == "ACTIVE"                                             # one finisher only
    clock[0] = at(315)
    tracking.streams[sid][2]["count"] = 3
    done = service.progress(sid)                                                                # AC-10.3
    assert done.status == "VALID_COMPLETED" and [p.reached_after_ms for p in done.participants] == [20000, 25000]
    assert len(scoring.received) == 1 and len(closed) == 1 and service.outcome(sid)["scored"]
    service.progress(sid)
    assert len(scoring.received) == 1 and len(closed) == 1                                      # closing happens once


def test_TC_SES_18_stops_pauses_finishes_and_restarts_through_the_service(world):
    service, store, challenge, tracking, scoring, clock, closed = world
    one = service.create("SOLO", False, "SQUAT", [Entrant(AHMED, "Ahmed", 1)]).session_id
    service.start(one)
    clock[0] = at(5)
    paused = service.pause(one, "POSITION_SWAP_UNCERTAIN", 1)
    assert paused.status == "PAUSED"
    with pytest.raises(WrongState):
        service.pause(one, "TRACKING_LOST", 1)
    stopped = service.report_discomfort(one, "PARTICIPANT", 1)                                  # AC-12.1
    assert stopped.status == "STOPPED" and scoring.received[-1]["status"] == "STOPPED"
    two = service.create("SOLO", True, "SQUAT", [Entrant(HEGAZY, "Hegazy", 1)]).session_id
    service.start(two)
    clock[0] = at(70)
    tracking.streams[two][1]["count"] = 1
    finished = service.finish(two)                                                              # the limit expired
    assert finished.status == "VALID_COMPLETED" and finished.time_limit_reached
    three = service.create("SOLO", True, "SQUAT", [Entrant(AHMED, "Ahmed", 1)]).session_id
    service.start(three)
    with pytest.raises(WrongState):
        service.finish(three)
    service.pause(three, "TRACKING_LOST", None)
    assert service.close_unresolved(three, "TRACKING_UNRESOLVED").status == "INCOMPLETE"         # AC-12.2
    four = service.create("SOLO", True, "SQUAT", [Entrant(HEGAZY, "Hegazy", 1)]).session_id
    service.start(four)
    active_discomfort = service.report_discomfort(four, "TRAINER", None)
    assert active_discomfort.status == "STOPPED"
    five = service.create("SOLO", True, "SQUAT", [Entrant(AHMED, "Ahmed", 1)]).session_id
    service.start(five)
    tracking.streams[five][1]["count"] = 2
    recovered = service.recover_after_restart()                                                 # AC-12.3
    assert [s.session_id for s in recovered] == [five] and recovered[0].last_reason() == "APPLICATION_RESTART"
    record = service.outcome(five)
    assert record["status"] == "INCOMPLETE" and not record["valid"] and record["interruption_reason"] == "APPLICATION_RESTART"
    assert record["participants"][0]["repetitions"] == 2 and tracking.calls[-1] == ("pause", five)
    six = service.create("SOLO", True, "SQUAT", [Entrant(HEGAZY, "Hegazy", 1)]).session_id
    service.start(six)
    service.pause(six, "TRACKING_LOST", 1)
    del tracking.streams[six]                                                                   # tracking is down too
    assert service.recover_after_restart()[0].status == "INCOMPLETE"
    assert len(closed) == 6


def test_TC_SES_19_an_outcome_scoring_did_not_confirm_stays_queued_until_delivered(world):
    service, store, challenge, tracking, scoring, clock, closed = world
    scoring.down = True
    sid = service.create("SOLO", True, "SQUAT", [Entrant(AHMED, "Ahmed", 1)]).session_id
    service.start(sid)
    tracking.streams[sid][1]["count"] = 3
    assert service.progress(sid).status == "VALID_COMPLETED"
    assert service.outcome(sid)["scored"] is False and store.unscored() == [sid]
    assert service.deliver_pending() == 0
    scoring.down = False
    assert service.deliver_pending() == 1 and service.outcome(sid)["score_result"] == "WINNER"
    store.scored.pop(sid)
    assert service.outcome(sid)["scored"] is False                                              # no outcome row yet
    store.live_ids = lambda: [sid]                                                              # closed meanwhile
    assert service.recover_after_restart()[0].status == "VALID_COMPLETED" and len(closed) == 1


# --- HTTP API ---------------------------------------------------------------------------------

@pytest.fixture
def api(monkeypatch, client, world):
    service, store, challenge, tracking, scoring, clock, closed = world
    for name in ("store", "challenge", "tracking", "scoring", "clock"):
        monkeypatch.setattr(MODULE.service, name, getattr(service, name))
    return client(MODULE.app), tracking, scoring, clock


def test_TC_SES_20_http_create_start_progress_and_read_the_outcome(api):
    http, tracking, scoring, clock = api
    body = {"mode": "LOCAL_1V1", "ranked": True, "exercise": "SQUAT", "participants": [
        {"member_id": str(AHMED), "display_name": "Ahmed", "position": 1},
        {"member_id": str(HEGAZY), "display_name": "Hegazy", "position": 2}]}
    created = http.post("/api/sessions", json=body)
    assert created.status_code == 201 and created.json()["rule"]["target_repetitions"] == 3
    sid = created.json()["session_id"]
    assert http.get(f"/api/sessions/{sid}/outcome").status_code == 409
    assert http.post(f"/api/sessions/{sid}/start").json()["status"] == "ACTIVE"
    paused = http.post(f"/api/sessions/{sid}/pause", json={"reason": "TRACKING_LOST", "position": 2})
    assert paused.json()["status"] == "PAUSED"
    refused = http.post(f"/api/sessions/{sid}/resume", json={"assignments_confirmed": False, "confirmed_by": "TRAINER"})
    assert refused.status_code == 409 and "Confirm" in refused.json()["detail"]
    assert http.post(f"/api/sessions/{sid}/resume", json={"assignments_confirmed": True, "confirmed_by": "TRAINER"}).status_code == 200
    for stream in tracking.streams[UUID(sid)].values():
        stream["count"] = 3
    assert http.post(f"/api/sessions/{sid}/progress").json()["status"] == "VALID_COMPLETED"
    outcome = http.get(f"/api/sessions/{sid}/outcome").json()
    assert outcome["valid"] and outcome["scored"] and outcome["score_result"] == "WINNER"
    assert http.post(f"/api/sessions/{sid}/outcome/delivery").json()["scored"]
    assert http.get(f"/api/sessions/{sid}").json()["remaining_ms"] == 60000 - outcome["active_ms"]


def test_TC_SES_21_http_errors_map_to_clear_statuses(api, monkeypatch):
    http, tracking, scoring, clock = api
    same = {"mode": "LOCAL_1V1", "ranked": True, "exercise": "SQUAT", "participants": [
        {"member_id": str(AHMED), "display_name": "A", "position": 1},
        {"member_id": str(AHMED), "display_name": "A", "position": 2}]}
    assert http.post("/api/sessions", json=same).status_code == 422                            # AC-09.4
    assert http.get(f"/api/sessions/{uuid4()}").status_code == 404
    solo = {"mode": "SOLO", "ranked": False, "exercise": "SQUAT",
            "participants": [{"member_id": str(AHMED), "display_name": "A", "position": 1}]}
    sid = http.post("/api/sessions", json=solo).json()["session_id"]
    assert http.post(f"/api/sessions/{sid}/discomfort", json={"reported_by": "TRAINER"}).status_code == 409
    http.post(f"/api/sessions/{sid}/start")
    http.post(f"/api/sessions/{sid}/pause", json={"reason": "TRACKING_LOST"})
    assert http.post(f"/api/sessions/{sid}/close", json={"reason": "TRACKING_UNRESOLVED"}).json()["status"] == "INCOMPLETE"
    sid = http.post("/api/sessions", json=solo).json()["session_id"]
    http.post(f"/api/sessions/{sid}/start")
    assert http.post(f"/api/sessions/{sid}/finish").status_code == 409
    assert http.post(f"/api/sessions/{sid}/discomfort", json={"reported_by": "PARTICIPANT", "position": 1}).json()["status"] == "STOPPED"
    sid = http.post("/api/sessions", json=solo).json()["session_id"]
    http.post(f"/api/sessions/{sid}/start")
    assert http.post("/api/session-recovery").json() == {"closed": [sid]}

    def down(*_a):
        raise DependencyUnavailable("Challenge Management")
    monkeypatch.setattr(MODULE.service.challenge, "next_challenge", down)
    assert http.post("/api/sessions", json=solo).status_code == 503

    def refused(*_a):
        raise DependencyRefused(409, "Challenge Management: A trainer has not approved a level")
    monkeypatch.setattr(MODULE.service.challenge, "next_challenge", refused)
    assert http.post("/api/sessions", json=solo).json()["detail"].startswith("Challenge Management")

    def teapot(*_a):
        raise DependencyRefused(418, "odd")
    monkeypatch.setattr(MODULE.service.challenge, "next_challenge", teapot)
    assert http.post("/api/sessions", json=solo).status_code == 409

    def broken(*_a):
        raise psycopg.OperationalError("down")
    monkeypatch.setattr(MODULE.service.store, "get", broken)
    assert http.get(f"/api/sessions/{sid}").status_code == 503


# --- Adapters ---------------------------------------------------------------------------------

class Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def opener_for(answers, seen):
    def opener(request, timeout):
        seen.append((request.get_method(), request.full_url, json.loads(request.data) if request.data else None))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Reply(json.dumps(answer).encode())
    return opener


def http_error(code, detail):
    return urllib.error.HTTPError("http://x", code, "error", {}, io.BytesIO(json.dumps({"detail": detail}).encode()))


def test_TC_SES_22_http_clients_map_answers_and_failures():
    seen = []
    rule = {"rule_version_id": str(RULE.rule_version_id), "exercise": "SQUAT", "level": 2, "target_repetitions": 3,
            "active_limit_ms": 60000, "reward_points": 15, "timeout_deduction": 3, "winner_rule": "FIRST_TO_TARGET"}
    assignment = uuid4()
    challenge = HttpChallenge("http://challenge/", opener_for([{"assignment_id": str(assignment), "rule": rule}], seen))
    assert challenge.next_challenge(AHMED, "SQUAT") == (assignment, RULE)
    assert seen[-1] == ("POST", f"http://challenge/api/challenges/members/{AHMED}/next", {"exercise": "SQUAT"})
    sid = uuid4()
    view = {"all_reliable": False, "participants": [{"position": 1, "accepted_count": 4, "reliable": True},
                                                    {"position": 2, "accepted_count": 1, "reliable": False}]}
    tracking = HttpTracking("http://tracking", opener_for([None, view, {}, {}], seen))
    tracking.assign(sid, 1, AHMED, "SQUAT")
    assert tracking.snapshot(sid) == TrackingSnapshot(False, {1: 4, 2: 1}, (2,))
    tracking.pause(sid)
    tracking.resume(sid)
    assert [s[1].rsplit("/", 1)[-1] for s in seen[-4:]] == ["participants", str(sid), "pause", "resume"]
    scoring = HttpScoring("http://scoring", opener_for([{"result": "TIE"}], seen))
    assert scoring.record({"session_id": "x"}) == {"result": "TIE"}
    with pytest.raises(DependencyRefused) as refused:
        HttpTracking("http://t", opener_for([http_error(409, "Counting stays paused")], seen)).resume(sid)
    assert refused.value.status == 409 and refused.value.detail == "Exercise Tracking: Counting stays paused"
    with pytest.raises(DependencyUnavailable):
        HttpChallenge("http://c", opener_for([http_error(503, "down")], seen)).next_challenge(AHMED, "SQUAT")
    with pytest.raises(DependencyUnavailable):
        HttpTracking("http://t", opener_for([OSError("refused")], seen)).snapshot(sid)
    for failure in (OSError("refused"), http_error(409, "conflict")):
        with pytest.raises(ScoringUnavailable):
            HttpScoring("http://s", opener_for([failure], seen)).record({})
    odd = urllib.error.HTTPError("http://x", 404, "x", {}, io.BytesIO(b"not json"))
    with pytest.raises(DependencyRefused) as unclear:
        HttpTracking("http://t", opener_for([odd], seen)).snapshot(sid)
    assert unclear.value.detail == "Exercise Tracking"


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
    return SqlSessionStore(ScriptedSettings(cursor)), cursor


def stored_rows(session, status="ACTIVE", started=T0, stops=()):
    head = {"session_id": session.session_id, "mode": session.mode, "ranked": session.ranked, "exercise": "SQUAT",
            "status": status, "active_limit_ms": 60000, "active_elapsed_ms": 0, "active_started_at": started,
            "winner_rule": "FIRST_TO_TARGET", "version": 3, "created_at": T0, "ended_at": None,
            "time_limit_reached": False, "stop_reported_by": None}
    people = [{"member_id": p.member_id, "position": p.position, "display_name": p.display_name, "accepted_count": 1,
               "target_reached_after_ms": None, "source_assignment_id": p.assignment_id,
               "source_rule_version": RULE.rule_version_id, "challenge_level": 2, "target_repetitions": 3,
               "reward_points": 15, "timeout_deduction": 3} for p in session.participants]
    return [head, people, list(stops)]


def test_TC_SES_23_sql_create_load_and_save_keep_the_rule_snapshot_and_interruptions():
    session = duel()
    store, cursor = sql(stored_rows(session, status="CREATED", started=None))
    created = store.create(session)
    statements = [s for s, _ in cursor.statements]
    assert statements[0].startswith("INSERT INTO sessions") and statements.count(statements[2]) == 2
    assert "participant_rule_snapshots" in statements[2] and created.rule == RULE and created.version == 3
    assert "FOR UPDATE" not in statements[4]
    store, cursor = sql(stored_rows(session))

    def decide(s):
        s.observe({1: 3, 2: 3}, at(30))
        s.finish(at(30))
    changed = store.change(session.session_id, decide)
    statements = [s for s, _ in cursor.statements]
    assert "FOR UPDATE" in statements[0] and statements[3].startswith("UPDATE sessions") and changed.version == 4
    assert statements[-1].startswith("INSERT INTO session_outcomes") and "ON CONFLICT (session_id) DO NOTHING" in statements[-1]
    assert cursor.statements[-1][1][2] == fingerprint(changed.outcome())
    stop = {"interruption_id": uuid4(), "reason": "TRACKING_LOST", "affected_member_id": AHMED, "started_at": T0,
            "resolved_at": None}
    store, cursor = sql(stored_rows(session, status="PAUSED", started=None, stops=[stop]))
    paused = store.change(session.session_id, lambda s: s.resume(True, True, at(40)))
    upsert = [p for s, p in cursor.statements if s.startswith("INSERT INTO session_interruptions")]
    assert paused.status == "ACTIVE" and upsert[0][5] == at(40)
    missing, _ = sql([None])
    with pytest.raises(UnknownSession):
        missing.change(uuid4(), lambda s: None)
    assert sql([None])[0].get(uuid4()) is None
    assert sql(stored_rows(session))[0].get(session.session_id).participants[1].display_name == "Hegazy"


def test_TC_SES_24_sql_queues_outcomes_and_migrates():
    sid = uuid4()
    assert sql([[{"session_id": sid}]])[0].live_ids() == [sid]
    store, cursor = sql([[{"session_id": sid}]])
    assert store.unscored() == [sid] and "scored_at IS NULL" in cursor.statements[0][0]
    assert sql([{"scored_at": T0, "score_result": "TIE"}])[0].score_state(sid) == {"scored": True, "score_result": "TIE"}
    assert sql([{"scored_at": None, "score_result": None}])[0].score_state(sid)["scored"] is False
    assert sql([None])[0].score_state(sid) is None
    store, cursor = sql([])
    store.mark_scored(sid, "WINNER")
    assert "COALESCE(scored_at" in cursor.statements[0][0] and cursor.statements[0][1] == ("WINNER", sid)
    store, cursor = sql([])
    store.migrate()
    assert "pg_advisory_xact_lock" in cursor.statements[0][0] and "session_outcomes" in cursor.statements[1][0]
