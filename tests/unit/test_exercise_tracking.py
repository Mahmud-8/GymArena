"""Unit tests for the exercise-tracking slice: counts and cues (US-02), pause recovery (US-04).

Every test carries its test-case ID (TC-ETS-<n>) in its name, continuing the
TC-ETS-01..09 contract tests. The HTTP tests use the shipped FastAPI app with an
in-memory store in place of PostgreSQL; the SQL adapter tests use a scripted
cursor, so no database or Docker runtime is needed.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import psycopg
import pytest

from conftest import _load_service_module

MODULE = _load_service_module("exercise-tracking-service")

from application.tracking import Change, SessionSnapshot, TrackingService  # noqa: E402
from domain.models import (  # noqa: E402
    ARMS_UP, DEFAULT_CONFIGS, SQUAT_DEPTH, CounterState, Event, NotReliable, Phase, PhaseRule, PoseFrame,
    StreamConflict, TrackingStream, UnknownStream, apply_frame,
)
from infrastructure.repository import SqlTrackingStore  # noqa: E402

SQUAT = DEFAULT_CONFIGS["SQUAT"]
JACK = DEFAULT_CONFIGS["JUMPING_JACK"]


def F(knee=170.0, arms=False, feet=False, vis=0.95):
    return PoseFrame(knee, arms, feet, vis)


FULL_SQUAT = [F(170), F(130), F(85), F(130), F(170)]
SHALLOW_SQUAT = [F(170), F(125), F(170)]
FULL_JACK = [F(arms=False, feet=False), F(arms=True, feet=True), F(arms=False, feet=False)]


class MemoryStore:
    """In-memory ITrackingStore with the same transaction rule as SqlTrackingStore."""

    def __init__(self):
        self.streams, self.diagnostics, self.repetitions = {}, [], []

    def change(self, session_id, decide):
        current = {p: s for (sid, p), s in self.streams.items() if sid == session_id}
        change = Change(dict(current))
        result = decide(change)                 # an exception leaves the store unchanged
        for stream in change.saved.values():
            self.streams[(session_id, stream.position)] = stream
        self.repetitions += [(s.position, s.accepted_count) for s in change.repetitions]
        self.diagnostics += [(session_id, p, e.value) for p, e in change.events]
        return result

    def config(self, exercise):
        return None

    def snapshot(self, session_id, limit):
        streams = sorted((s for (sid, _), s in self.streams.items() if sid == session_id), key=lambda s: s.position)
        rows = [{"reason_code": e, "position": p, "observed_at": datetime.now(timezone.utc)}
                for sid, p, e in reversed(self.diagnostics) if sid == session_id]
        return SessionSnapshot(session_id, streams, rows[:limit])


def stream(exercise="SQUAT", active=True, **kw):
    return TrackingStream(uuid4(), 1, uuid4(), exercise, active=active, **kw)


def run(s, frames, config=SQUAT):
    results = []
    for frame in frames:
        result = apply_frame(s, frame, config)
        s = result.stream
        results.append(result)
    return s, results


@pytest.fixture
def tracking():
    store = MemoryStore()
    session = uuid4()
    service = TrackingService(store)
    service.assign(session, 1, uuid4(), "SQUAT")
    service.assign(session, 2, uuid4(), "JUMPING_JACK")
    service.resume(session)
    return service, store, session


def feed(service, session, position, frames):
    return [service.submit_frame(session, position, f) for f in frames]


# --- US-02: counts and cues ---------------------------------------------------------------

def test_TC_ETS_10_a_full_squat_cycle_is_counted_once_when_the_next_cycle_starts():
    s, results = run(stream(), FULL_SQUAT)
    assert [r.repetition_accepted for r in results] == [False, False, False, False, True]
    assert s.accepted_count == 1 and s.counter_state is CounterState.CYCLE_STARTED


def test_TC_ETS_11_a_full_jumping_jack_cycle_is_counted_and_phases_follow_the_rules():
    s, results = run(stream("JUMPING_JACK"), FULL_JACK, JACK)
    assert s.accepted_count == 1 and results[-1].repetition_accepted
    assert JACK.phase_of(F(arms=True, feet=False)) is Phase.BETWEEN
    assert SQUAT.phase_of(F(120)) is Phase.BETWEEN


def test_TC_ETS_12_an_accepted_repetition_updates_only_that_participants_count(tracking):
    """AC-02.1"""
    service, store, session = tracking
    feed(service, session, 1, FULL_SQUAT + FULL_SQUAT[1:])
    view = service.session(session)
    counts = {s.position: s.accepted_count for s in view.streams}
    assert counts == {1: 2, 2: 0}
    assert store.repetitions == [(1, 1), (1, 2)]


def test_TC_ETS_13_a_shallow_squat_shows_the_depth_cue_with_clear_evidence():
    """AC-02.2: the configured cue appears when the evidence is sufficient."""
    s, results = run(stream(), SHALLOW_SQUAT)
    assert results[-1].cue == SQUAT_DEPTH and s.last_cue == "SQUAT_DEPTH"
    assert s.accepted_count == 0


def test_TC_ETS_14_insufficient_evidence_gives_no_inferred_correction():
    """AC-02.2: visibility 0.70 is enough to count (0.60) but not to correct (0.80)."""
    s, results = run(stream(), [F(170, vis=0.7), F(125, vis=0.7), F(170, vis=0.7)])
    assert all(r.cue is None for r in results) and s.reliable
    full, counted = run(stream(), [F(v, vis=0.7) for v in (170, 85, 170)])
    assert full.accepted_count == 1


def test_TC_ETS_15_a_full_squat_and_a_correct_jumping_jack_show_no_cue():
    _, squat = run(stream(), FULL_SQUAT)
    _, jack = run(stream("JUMPING_JACK"), FULL_JACK, JACK)
    assert all(r.cue is None for r in squat + jack)


def test_TC_ETS_16_feet_apart_with_arms_down_shows_the_arms_cue():
    _, results = run(stream("JUMPING_JACK"), [F(), F(arms=False, feet=True)], JACK)
    assert results[-1].cue == ARMS_UP


# --- US-04: pause recovery ------------------------------------------------------------------

def test_TC_ETS_17_pausing_discards_the_partial_cycle_and_nothing_counts_while_paused(tracking):
    """AC-04.1"""
    service, store, session = tracking
    feed(service, session, 1, [F(170), F(120), F(85)])           # bottom reached, not finished
    events = service.pause(session)
    assert events == [Event.COUNTING_PAUSED, Event.PARTIAL_DISCARDED]
    results = feed(service, session, 1, [F(170), F(85), F(170)])
    assert not any(r.repetition_accepted for r in results)
    snapshot = service.session(session)
    assert snapshot.streams[0].accepted_count == 0 and not snapshot.active
    assert snapshot.streams[0].counter_state is CounterState.WAITING_FOR_START


def test_TC_ETS_18_after_resume_one_new_full_cycle_is_exactly_one_repetition(tracking):
    """AC-04.3"""
    service, _, session = tracking
    feed(service, session, 1, [F(170), F(85)])
    service.pause(session)
    service.resume(session)
    results = feed(service, session, 1, [F(170)] + FULL_SQUAT[1:])
    assert [r.repetition_accepted for r in results].count(True) == 1
    assert results[-1].stream.accepted_count == 1


def test_TC_ETS_19_losing_tracking_discards_the_cycle_and_is_reported_once():
    s, results = run(stream(), [F(170), F(85), F(85, vis=0.2), F(85, vis=0.1), F(170)])
    assert results[2].events == [Event.TRACKING_LOST, Event.PARTIAL_DISCARDED]
    assert results[3].events == []
    assert results[4].events == [Event.TRACKING_RESTORED] and not results[4].repetition_accepted


def test_TC_ETS_20_reliable_status_is_reported_when_all_positions_are_tracked_again(tracking):
    """AC-04.2: the session-reliable event comes only when every position is tracked."""
    service, _, session = tracking
    service.pause(session)
    feed(service, session, 1, [F(vis=0.1)])
    feed(service, session, 2, [F(vis=0.1)])
    with pytest.raises(NotReliable):
        service.resume(session)
    first = feed(service, session, 1, [F()])[0]
    assert first.events == [Event.TRACKING_RESTORED]
    second = feed(service, session, 2, [F()])[0]
    assert second.events == [Event.TRACKING_RESTORED, Event.SESSION_RELIABLE]
    # Counting still waits for session control.
    assert not any(r.repetition_accepted for r in feed(service, session, 1, FULL_SQUAT))
    assert service.resume(session) == [Event.COUNTING_RESUMED]


def test_TC_ETS_21_assignment_is_idempotent_and_conflicts_are_refused():
    service, session, member = TrackingService(MemoryStore()), uuid4(), uuid4()
    first, created = service.assign(session, 1, member, "SQUAT")
    again, created_again = service.assign(session, 1, member, "SQUAT")
    assert created and not created_again and first == again
    with pytest.raises(StreamConflict):
        service.assign(session, 1, uuid4(), "SQUAT")
    with pytest.raises(StreamConflict):
        service.assign(session, 2, member, "JUMPING_JACK")
    with pytest.raises(UnknownStream):
        service.submit_frame(session, 2, F())
    for call in (service.pause, service.resume, service.session):
        with pytest.raises(UnknownStream):
            call(uuid4())


def test_TC_ETS_22_invalid_frames_and_rules_are_rejected():
    with pytest.raises(ValueError):
        PoseFrame(170, False, False, 1.5)
    with pytest.raises(ValueError):
        PoseFrame(200, False, False, 0.9)
    with pytest.raises(ValueError):
        PhaseRule(Phase.BETWEEN, "knee_angle", "GE", 1)
    with pytest.raises(ValueError):
        PhaseRule(Phase.START, "elbow", "GE", 1)


# --- HTTP API -------------------------------------------------------------------------------

@pytest.fixture
def api(monkeypatch, client):
    memory = MemoryStore()
    monkeypatch.setattr(MODULE.service, "store", memory)
    return client(MODULE.app), memory


def test_TC_ETS_23_http_flow_counts_cues_pauses_and_resumes(api):
    http, _ = api
    session = uuid4()
    base = f"/api/tracking/sessions/{session}"
    p1 = {"position": 1, "member_id": str(uuid4()), "exercise": "SQUAT"}
    assert http.post(base + "/participants", json=p1).status_code == 201
    assert http.post(base + "/participants", json=p1).status_code == 200
    assert http.post(base + "/participants", json={**p1, "position": 2}).status_code == 409
    assert http.post(base + "/resume").json()["events"] == ["COUNTING_RESUMED"]
    frames = [{"knee_angle": k, "arms_up": False, "feet_apart": False, "visibility": 0.95}
              for k in (170, 85, 170, 125, 170)]
    replies = [http.post(base + "/participants/1/frames", json=f).json() for f in frames]
    assert replies[2]["repetition_accepted"] and replies[2]["accepted_count"] == 1
    assert replies[4]["cue"]["code"] == "SQUAT_DEPTH"
    paused = http.post(base + "/pause").json()
    assert paused["session"]["active"] is False and paused["events"][0] == "COUNTING_PAUSED"
    view = http.get(base).json()
    assert view["participants"][0]["accepted_count"] == 1 and view["all_reliable"] is True
    assert view["diagnostics"][0]["reason_code"] in {"COUNTING_PAUSED", "PARTIAL_DISCARDED"}


def test_TC_ETS_24_http_errors_map_to_clear_statuses(api, monkeypatch):
    http, _ = api
    session = uuid4()
    base = f"/api/tracking/sessions/{session}"
    frame = {"knee_angle": 170, "arms_up": False, "feet_apart": False, "visibility": 0.95}
    assert http.post(base + "/participants/1/frames", json=frame).status_code == 404
    assert http.get(base).status_code == 404
    assert http.post(base + "/participants/3/frames", json=frame).status_code == 422
    assert http.post(base + "/participants", json={"position": 1, "member_id": str(uuid4()),
                                                   "exercise": "PUSH_UP"}).status_code == 422
    http.post(base + "/participants", json={"position": 1, "member_id": str(uuid4()), "exercise": "SQUAT"})
    http.post(base + "/participants/1/frames", json={**frame, "visibility": 0.1})
    refused = http.post(base + "/resume")
    assert refused.status_code == 409 and "tracked again" in refused.json()["detail"]

    def broken(*_a, **_k):
        raise psycopg.OperationalError("down")
    monkeypatch.setattr(MODULE.service.store, "snapshot", broken)
    assert http.get(base).status_code == 503

    def invalid(*_a, **_k):
        raise ValueError("bad rule")
    monkeypatch.setattr(MODULE.service.store, "snapshot", invalid)
    assert http.get(base).json() == {"detail": "bad rule"}


def test_TC_ETS_25_accepted_repetitions_are_counted_in_prometheus(api):
    http, _ = api
    session = uuid4()
    base = f"/api/tracking/sessions/{session}"
    before = MODULE.REPETITIONS.labels("JUMPING_JACK", "2")._value.get()
    http.post(base + "/participants", json={"position": 2, "member_id": str(uuid4()), "exercise": "JUMPING_JACK"})
    http.post(base + "/resume")
    for arms in (False, True, False):
        http.post(base + "/participants/2/frames",
                  json={"knee_angle": 170, "arms_up": arms, "feet_apart": arms, "visibility": 0.9})
    assert MODULE.REPETITIONS.labels("JUMPING_JACK", "2")._value.get() == before + 1
    assert "gymarena_repetitions_accepted_total" in http.get("/metrics").text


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

    def execute(self, sql, params=None):
        return self._cursor.execute(sql, params)


class ScriptedSettings:
    def __init__(self, cursor):
        self.cursor = cursor

    def connect(self):
        return ScriptedConnection(self.cursor)


def row(session, position=1, **kw):
    base = {"session_id": session, "position": position, "member_id": uuid4(), "exercise": "SQUAT",
            "counter_state": "END_REACHED", "accepted_count": 2, "active": True, "reliable": True,
            "cycle_min_angle": 85, "last_cue": None}
    return {**base, **kw}


def test_TC_ETS_26_sql_change_locks_the_session_and_saves_streams_repetitions_and_events():
    session = uuid4()
    cursor = ScriptedCursor([[row(session)], None])     # no stored config: version 1 defaults
    store = SqlTrackingStore(ScriptedSettings(cursor))
    result = TrackingService(store).submit_frame(session, 1, F(170))
    assert result.repetition_accepted and result.stream.accepted_count == 3
    sql = [s for s, _ in cursor.statements]
    assert "pg_advisory_xact_lock" in sql[0] and sql[1].startswith("SELECT session_id")
    assert "exercise_configs" in sql[2]
    assert sql[3].startswith("INSERT INTO tracking_streams") and "ON CONFLICT" in sql[3]
    assert sql[4].startswith("INSERT INTO accepted_repetitions") and cursor.statements[4][1][2] == 3
    assert len(sql) == 5

    cursor = ScriptedCursor([[row(session, reliable=False, active=False)]])
    TrackingService(SqlTrackingStore(ScriptedSettings(cursor))).pause(session)
    reasons = [p[3] for s, p in cursor.statements if s.startswith("INSERT INTO tracking_diagnostics")]
    assert reasons == ["COUNTING_PAUSED", "PARTIAL_DISCARDED"]
    assert cursor.statements[-2][1][2] is None          # a session-level event has no member


def test_TC_ETS_27_sql_config_and_snapshot_map_rows_to_domain_objects():
    cursor = ScriptedCursor([
        {"config_id": uuid4(), "version": 2, "min_visibility": 0.7},
        [{"phase": 0, "feature_name": "knee_angle", "comparison": "GE", "threshold": 150},
         {"phase": 1, "feature_name": "knee_angle", "comparison": "LE", "threshold": 100}],
        None,
    ])
    store = SqlTrackingStore(ScriptedSettings(cursor))
    config = store.config("SQUAT")
    assert config.version == 2 and config.min_visibility == 0.7
    assert config.phase_of(F(155)) is Phase.START and config.phase_of(F(95)) is Phase.END
    assert store.config("SQUAT") is None

    session = uuid4()
    cursor = ScriptedCursor([[row(session, cycle_min_angle=None)], [{"reason_code": "TRACKING_LOST"}]])
    snapshot = SqlTrackingStore(ScriptedSettings(cursor)).snapshot(session, 5)
    assert snapshot.streams[0].counter_state is CounterState.END_REACHED
    assert snapshot.streams[0].cycle_min_angle is None and snapshot.diagnostics[0]["reason_code"] == "TRACKING_LOST"
    assert snapshot.active and snapshot.all_reliable


def test_TC_ETS_28_the_service_uses_the_stored_config_and_the_migration_is_applied():
    session = uuid4()
    cursor = ScriptedCursor([
        [row(session, counter_state="CYCLE_STARTED", accepted_count=0, cycle_min_angle=None)],
        {"config_id": uuid4(), "version": 2, "min_visibility": 0.6},
        [{"phase": 1, "feature_name": "knee_angle", "comparison": "LE", "threshold": 120}],
    ])
    result = TrackingService(SqlTrackingStore(ScriptedSettings(cursor))).submit_frame(session, 1, F(115))
    assert result.stream.counter_state is CounterState.END_REACHED   # 115 is the bottom in version 2

    cursor = ScriptedCursor([])
    SqlTrackingStore(ScriptedSettings(cursor)).migrate()
    assert "pg_advisory_xact_lock" in cursor.statements[0][0]
    assert "CREATE TABLE IF NOT EXISTS \"tracking_streams\"" in cursor.statements[1][0]
