"""Solo or local 1v1 attempt (US-09 to US-12, FR-05, FR-06).

The same state machine as ChallengeSession in domain-java:
CREATED -> ACTIVE <-> PAUSED -> VALID_COMPLETED | STOPPED | INCOMPLETE.
The common active timer is stored as elapsed milliseconds plus the instant it last started,
so any replica can serve the next request and a pause never advances the active time.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

LIVE = ("ACTIVE", "PAUSED")
FINAL = ("VALID_COMPLETED", "STOPPED", "INCOMPLETE")
PAUSE_REASONS = ("TRACKING_LOST", "POSITION_SWAP_UNCERTAIN")
CLOSE_REASONS = ("TRACKING_UNRESOLVED", "IDENTITY_UNRESOLVED")


class InvalidSession(ValueError):
    """The request cannot create a fair session (AC-09.4, compatible rules)."""


class WrongState(Exception):
    """The operation is not allowed in the current session state."""

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class UnknownSession(Exception):
    """No session has that identifier."""


@dataclass(frozen=True)
class RuleSnapshot:
    """Fixed copy of the approved rule taken when the session is created (AC-09.1, AC-09.3)."""
    rule_version_id: UUID
    exercise: str
    level: int
    target_repetitions: int
    active_limit_ms: int
    reward_points: int
    timeout_deduction: int
    winner_rule: str


@dataclass
class Participant:
    member_id: UUID
    display_name: str
    position: int
    assignment_id: UUID
    accepted_count: int = 0
    reached_after_ms: int | None = None


@dataclass
class Interruption:
    interruption_id: UUID
    reason: str
    member_id: UUID | None
    started_at: datetime
    resolved_at: datetime | None = None


@dataclass
class Session:
    session_id: UUID
    mode: str
    ranked: bool
    rule: RuleSnapshot
    participants: list[Participant]
    status: str = "CREATED"
    active_elapsed_ms: int = 0
    active_started_at: datetime | None = None
    created_at: datetime | None = None
    ended_at: datetime | None = None
    time_limit_reached: bool = False
    stop_reported_by: str | None = None
    interruptions: list[Interruption] = field(default_factory=list)
    version: int = 1

    @staticmethod
    def create(session_id: UUID, mode: str, ranked: bool, participants: list[Participant],
               rules: list[RuleSnapshot]) -> "Session":
        """AC-09.1, AC-09.2, AC-09.4: one member for solo, two distinct members on compatible rules for 1v1."""
        check_entrants(mode, [p.member_id for p in participants], [p.position for p in participants])
        if len({r.rule_version_id for r in rules}) != 1:
            raise InvalidSession("Both members need the same approved rule version (same exercise and level) for a fair 1v1.")
        return Session(session_id, mode, ranked, rules[0], sorted(participants, key=lambda p: p.position))

    # --- timer -----------------------------------------------------------------------------
    def active_ms(self, now: datetime) -> int:
        """AC-11.2: only ACTIVE intervals count; paused wall-clock time is never added."""
        if self.active_started_at is None:
            return self.active_elapsed_ms
        return self.active_elapsed_ms + max(0, int((now - self.active_started_at).total_seconds() * 1000))

    def _stop_timer(self, now: datetime):
        self.active_elapsed_ms = self.active_ms(now)
        self.active_started_at = None

    def require(self, *states: str, action: str):
        if self.status not in states:
            raise WrongState(f"Cannot {action} a session that is {self.status}.")

    def participant(self, position: int) -> Participant:
        for p in self.participants:
            if p.position == position:
                return p
        raise InvalidSession(f"No participant stands at position {position}.")

    def all_targets_reached(self) -> bool:
        return all(p.accepted_count >= self.rule.target_repetitions for p in self.participants)

    def time_expired(self, now: datetime) -> bool:
        return self.active_ms(now) >= self.rule.active_limit_ms

    # --- transitions -----------------------------------------------------------------------
    def start(self, all_reliable: bool, now: datetime):
        """AC-10.1, AC-10.2: start only when every position is reliable; one common timer starts."""
        self.require("CREATED", action="start")
        if not all_reliable:
            raise WrongState("The session cannot start until every assigned position is tracked reliably.")
        self.status, self.active_started_at = "ACTIVE", now

    def observe(self, counts: dict[int, int], now: datetime):
        """Copy accepted counts from tracking and stamp when each participant first reached the target."""
        if self.status != "ACTIVE":
            return
        elapsed = self.active_ms(now)
        for p in self.participants:
            p.accepted_count = max(p.accepted_count, counts.get(p.position, p.accepted_count))
            if p.reached_after_ms is None and p.accepted_count >= self.rule.target_repetitions:
                p.reached_after_ms = min(elapsed, self.rule.active_limit_ms)

    def pause(self, reason: str, position: int | None, now: datetime):
        """AC-11.1: either participant losing tracking pauses both counters and the common timer."""
        self.require("ACTIVE", action="pause")
        if reason not in PAUSE_REASONS:
            raise InvalidSession(f"Pause reason must be one of {', '.join(PAUSE_REASONS)}.")
        member = self.participant(position).member_id if position is not None else None
        self._stop_timer(now)
        self.interruptions.append(Interruption(_new_id(self, len(self.interruptions)), reason, member, now))
        self.status = "PAUSED"

    def resume(self, tracking_reliable: bool, assignments_confirmed: bool, now: datetime):
        """AC-11.3: reliable poses alone never resume; the assignments must be confirmed too."""
        self.require("PAUSED", action="resume")
        if not assignments_confirmed:
            raise WrongState("Confirm which member stands at each position before resuming.")
        if not tracking_reliable:
            raise WrongState("Tracking is not reliable at every position yet.")
        for interruption in self.interruptions:
            if interruption.resolved_at is None:
                interruption.resolved_at = now
        self.status, self.active_started_at = "ACTIVE", now

    def finish(self, now: datetime):
        """AC-10.3: valid when all targets are reached or the common limit expired; one finisher alone is not enough."""
        self.require("ACTIVE", action="finish")
        expired = self.time_expired(now)
        if not self.all_targets_reached() and not expired:
            raise WrongState("Targets are not all reached and the common active time has not expired.")
        self._stop_timer(now)
        self.active_elapsed_ms = min(self.active_elapsed_ms, self.rule.active_limit_ms)
        self.time_limit_reached = expired and not self.all_targets_reached()
        self._close("VALID_COMPLETED", now)

    def stop_for_discomfort(self, reported_by: str, member_position: int | None, now: datetime):
        """AC-12.1: the stop reason is recorded and the outcome carries no scoring penalty."""
        self.require(*LIVE, action="stop")
        member = self.participant(member_position).member_id if member_position is not None else None
        self._stop_timer(now)
        self.interruptions.append(Interruption(_new_id(self, len(self.interruptions)), "DISCOMFORT", member, now, now))
        self.stop_reported_by = reported_by
        self._close("STOPPED", now)

    def close_unresolved(self, reason: str, now: datetime):
        """AC-12.2: a paused attempt whose tracking or identity cannot be resolved is INCOMPLETE."""
        self.require("PAUSED", action="close")
        if reason not in CLOSE_REASONS:
            raise InvalidSession(f"Close reason must be one of {', '.join(CLOSE_REASONS)}.")
        self.interruptions.append(Interruption(_new_id(self, len(self.interruptions)), reason, None, now, now))
        self._close("INCOMPLETE", now)

    def interrupt_by_restart(self, now: datetime):
        """AC-12.3: an application restart ends a live attempt as INCOMPLETE; active time so far is kept."""
        self.require(*LIVE, action="recover")
        self._stop_timer(now)
        self.interruptions.append(Interruption(_new_id(self, len(self.interruptions)), "APPLICATION_RESTART", None, now, now))
        self._close("INCOMPLETE", now)

    def _close(self, status: str, now: datetime):
        for interruption in self.interruptions:
            if interruption.resolved_at is None:
                interruption.resolved_at = now
        self.status, self.ended_at = status, now

    # --- outcome ---------------------------------------------------------------------------
    def last_reason(self) -> str | None:
        return self.interruptions[-1].reason if self.interruptions else None

    def outcome(self) -> dict:
        """AC-12.3: members, counts, active time, interruption reason and validity; the body Scoring receives."""
        if self.status not in FINAL:
            raise WrongState(f"The outcome is available once the session is closed, not while it is {self.status}.")
        rule = self.rule
        return {
            "session_id": str(self.session_id), "status": self.status, "ranked": self.ranked,
            "time_limit_reached": self.time_limit_reached, "winner_rule": rule.winner_rule,
            "exercise": rule.exercise, "challenge_level": rule.level, "rule_version_id": str(rule.rule_version_id),
            "participants": [{
                "member_id": str(p.member_id), "display_name": p.display_name, "repetitions": p.accepted_count,
                "target": rule.target_repetitions, "completion_points": rule.reward_points,
                "timeout_deduction": rule.timeout_deduction, "target_reached_after_ms": p.reached_after_ms,
            } for p in self.participants],
        }


def fingerprint(outcome: dict) -> str:
    return hashlib.sha256(json.dumps(outcome, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _new_id(session: Session, index: int) -> UUID:
    """Interruption ids derive from the session id and their order, so a retried save cannot duplicate one."""
    digest = hashlib.sha256(session.session_id.bytes + index.to_bytes(4, "big")).digest()
    return UUID(bytes=digest[:16], version=4)


def check_entrants(mode: str, members: list[UUID], positions: list[int]):
    """AC-09.4: SOLO has one member; LOCAL_1V1 has two different members on two different positions."""
    if mode not in ("SOLO", "LOCAL_1V1"):
        raise InvalidSession("Mode must be SOLO or LOCAL_1V1.")
    expected = 1 if mode == "SOLO" else 2
    if len(members) != expected:
        raise InvalidSession(f"{mode} needs exactly {expected} participant(s).")
    if len(set(members)) != len(members):
        raise InvalidSession("Confirm two different members; the same profile cannot take both positions.")
    if len(set(positions)) != len(positions):
        raise InvalidSession("Each participant needs a different floor position.")
