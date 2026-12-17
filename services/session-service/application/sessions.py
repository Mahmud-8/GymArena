"""ISessionControl use cases (US-09 to US-12): the same steps as SessionLifecycle in domain-java.

Every change runs inside store.change, which holds the session row lock, so two kiosks or two
replicas cannot move one session at the same time. Tracking is told to pause or resume inside the
same step. When a step closes the session, the finalized outcome is handed to Score Management
after the commit; if Scoring does not confirm it, it stays queued and is delivered later (Scoring
ignores a repeat of the same outcome, so a retry never doubles points).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Protocol
from uuid import UUID, uuid4

from domain.models import FINAL, LIVE, Participant, RuleSnapshot, Session, UnknownSession, check_entrants


class ISessionStore(Protocol):
    def create(self, session: Session) -> Session: ...
    def change(self, session_id: UUID, decide: Callable[[Session], object]) -> Session: ...
    def get(self, session_id: UUID) -> Session | None: ...
    def live_ids(self) -> list[UUID]: ...
    def unscored(self) -> list[UUID]: ...
    def score_state(self, session_id: UUID) -> dict | None: ...
    def mark_scored(self, session_id: UUID, result: str) -> None: ...


class IChallenge(Protocol):
    def next_challenge(self, member_id: UUID, exercise: str) -> tuple[UUID, RuleSnapshot]: ...


class ITracking(Protocol):
    def assign(self, session_id: UUID, position: int, member_id: UUID, exercise: str) -> None: ...
    def snapshot(self, session_id: UUID) -> "TrackingSnapshot": ...
    def pause(self, session_id: UUID) -> None: ...
    def resume(self, session_id: UUID) -> None: ...


class IScoring(Protocol):
    def record(self, outcome: dict) -> dict: ...


class ScoringUnavailable(Exception):
    """Score Management did not confirm the outcome; it stays queued for the next delivery."""


@dataclass(frozen=True)
class TrackingSnapshot:
    all_reliable: bool
    counts: dict[int, int]
    unreliable_positions: tuple[int, ...] = ()


@dataclass(frozen=True)
class Entrant:
    member_id: UUID
    display_name: str
    position: int


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SessionService:
    def __init__(self, store: ISessionStore, challenge: IChallenge, tracking: ITracking, scoring: IScoring,
                 clock: Callable[[], datetime] = utc_now, on_closed: Callable[[Session], None] = lambda s: None):
        self.store, self.challenge, self.tracking, self.scoring = store, challenge, tracking, scoring
        self.clock, self.on_closed = clock, on_closed

    # --- US-09 --------------------------------------------------------------------------------
    def create(self, mode: str, ranked: bool, exercise: str, entrants: list[Entrant]) -> Session:
        """AC-09.1/09.2: each member's next approved challenge becomes the session's fixed rule snapshot."""
        check_entrants(mode, [e.member_id for e in entrants], [e.position for e in entrants])   # AC-09.4 first
        assigned = [self.challenge.next_challenge(e.member_id, exercise) for e in entrants]
        session = Session.create(
            uuid4(), mode, ranked,
            [Participant(e.member_id, e.display_name, e.position, assignment_id)
             for e, (assignment_id, _rule) in zip(entrants, assigned)],
            [rule for _assignment, rule in assigned])
        for p in session.participants:
            self.tracking.assign(session.session_id, p.position, p.member_id, exercise)
        return self.store.create(session)

    # --- US-10 --------------------------------------------------------------------------------
    def start(self, session_id: UUID) -> Session:
        """AC-10.1/10.2: no start unless every position is reliable; then one common timer and counting start."""
        def decide(session: Session):
            session.start(self.tracking.snapshot(session_id).all_reliable, self.clock())
            self.tracking.resume(session_id)
        return self._change(session_id, decide)

    def progress(self, session_id: UUID) -> Session:
        """Read the counts; pause on lost tracking (AC-11.1); close when all targets or the limit are reached (AC-10.3)."""
        def decide(session: Session):
            if session.status != "ACTIVE":
                return
            snapshot = self.tracking.snapshot(session_id)
            now = self.clock()
            session.observe(snapshot.counts, now)
            if not snapshot.all_reliable:
                session.pause("TRACKING_LOST", (snapshot.unreliable_positions or (None,))[0], now)
                self.tracking.pause(session_id)
            elif session.all_targets_reached() or session.time_expired(now):
                session.finish(now)
                self.tracking.pause(session_id)
        return self._change(session_id, decide)

    def finish(self, session_id: UUID) -> Session:
        """AC-10.3: a valid outcome only when all targets are reached or the common limit expired."""
        def decide(session: Session):
            session.require("ACTIVE", action="finish")
            now = self.clock()
            session.observe(self.tracking.snapshot(session_id).counts, now)
            session.finish(now)
            self.tracking.pause(session_id)
        return self._change(session_id, decide)

    # --- US-11 --------------------------------------------------------------------------------
    def pause(self, session_id: UUID, reason: str, position: int | None) -> Session:
        """AC-11.1: both counters and the common timer pause together."""
        def decide(session: Session):
            session.require("ACTIVE", action="pause")
            now = self.clock()
            session.observe(self.tracking.snapshot(session_id).counts, now)
            session.pause(reason, position, now)
            self.tracking.pause(session_id)
        return self._change(session_id, decide)

    def resume(self, session_id: UUID, assignments_confirmed: bool) -> Session:
        """AC-11.3: the same session continues only after reliable tracking and confirmed assignments."""
        def decide(session: Session):
            session.require("PAUSED", action="resume")
            session.resume(self.tracking.snapshot(session_id).all_reliable, assignments_confirmed, self.clock())
            self.tracking.resume(session_id)
        return self._change(session_id, decide)

    # --- US-12 --------------------------------------------------------------------------------
    def report_discomfort(self, session_id: UUID, reported_by: str, position: int | None) -> Session:
        """AC-12.1: STOPPED with the reason recorded; Scoring gives no penalty for a stopped outcome."""
        def decide(session: Session):
            session.require(*LIVE, action="stop")
            now = self.clock()
            if session.status == "ACTIVE":
                session.observe(self.tracking.snapshot(session_id).counts, now)
            session.stop_for_discomfort(reported_by, position, now)
            self.tracking.pause(session_id)
        return self._change(session_id, decide)

    def close_unresolved(self, session_id: UUID, reason: str) -> Session:
        """AC-12.2: INCOMPLETE, so Scoring never names an automatic winner."""
        return self._change(session_id, lambda s: s.close_unresolved(reason, self.clock()))

    def recover_after_restart(self) -> list[Session]:
        """AC-12.3: every live attempt found after a restart becomes INCOMPLETE (APPLICATION_RESTART)."""
        def decide(session: Session):
            if session.status not in LIVE:
                return
            now = self.clock()
            try:                           # keep the counts tracking accepted before the restart
                if session.status == "ACTIVE":
                    session.observe(self.tracking.snapshot(session.session_id).counts, now)
                self.tracking.pause(session.session_id)
            except Exception:              # tracking may be restarting too: keep the last synced counts
                pass
            session.interrupt_by_restart(now)
        return [self._change(session_id, decide) for session_id in self.store.live_ids()]

    # --- reads and delivery -------------------------------------------------------------------
    def get(self, session_id: UUID) -> Session:
        session = self.store.get(session_id)
        if session is None:
            raise UnknownSession
        return session

    def outcome(self, session_id: UUID) -> dict:
        """AC-12.3: members, counts, active time, interruption reason, validity, and whether Scoring confirmed it."""
        session = self.get(session_id)
        record = session.outcome()
        record.update(active_ms=session.active_elapsed_ms, interruption_reason=session.last_reason(),
                      valid=session.status == "VALID_COMPLETED", stop_reported_by=session.stop_reported_by,
                      **(self.store.score_state(session_id) or {"scored": False, "score_result": None}))
        return record

    def deliver(self, session_id: UUID) -> dict:
        """Send the stored outcome to Scoring; a repeat is harmless because Scoring de-duplicates it."""
        receipt = self.scoring.record(self.get(session_id).outcome())
        self.store.mark_scored(session_id, receipt["result"])
        return receipt

    def deliver_pending(self) -> int:
        delivered = 0
        for session_id in self.store.unscored():
            try:
                self.deliver(session_id)
            except ScoringUnavailable:
                break
            delivered += 1
        return delivered

    def _change(self, session_id: UUID, decide: Callable[[Session], object]) -> Session:
        before = []

        def run(session: Session):
            before.append(session.status)
            decide(session)
        session = self.store.change(session_id, run)
        if before and before[0] not in FINAL and session.status in FINAL:
            self.on_closed(session)
            try:
                self.deliver(session_id)
            except ScoringUnavailable:
                pass                       # stays queued: GET .../outcome shows scored=false until delivered
        return session
