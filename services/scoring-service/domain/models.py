"""Outcome scoring, duplicate prevention and 1v1 winners (FR-15, FR-16).

The rules match the Java domain model (com.gymarena.scoring): points only for a valid completed
outcome, a fixed winner rule for 1v1, no automatic winner otherwise, and each finalized
outcome applied at most once.
"""
import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from uuid import UUID

STATUSES = ("VALID_COMPLETED", "INCOMPLETE", "STOPPED")
WINNER_RULES = ("MOST_REPETITIONS", "FIRST_TO_TARGET")


@dataclass(frozen=True)
class ParticipantResult:
    member_id: UUID
    display_name: str
    repetitions: int
    target: int
    completion_points: int
    timeout_deduction: int
    target_reached_after_ms: int | None = None

    def __post_init__(self):
        if self.repetitions < 0 or self.target <= 0 or self.completion_points < 0 or self.timeout_deduction < 0:
            raise ValueError("Invalid participant result")
        if self.reached_target and self.target_reached_after_ms is None:
            object.__setattr__(self, "target_reached_after_ms", 0)

    @property
    def reached_target(self) -> bool:
        return self.repetitions >= self.target


@dataclass(frozen=True)
class SessionOutcome:
    session_id: UUID
    status: str
    ranked: bool
    time_limit_reached: bool
    winner_rule: str
    exercise: str
    challenge_level: int
    rule_version_id: UUID
    participants: tuple[ParticipantResult, ...]

    def __post_init__(self):
        if self.status not in STATUSES or self.winner_rule not in WINNER_RULES:
            raise ValueError("Unknown outcome status or winner rule")
        if not 1 <= len(self.participants) <= 2:
            raise ValueError("A session has one or two participants")
        if len({p.member_id for p in self.participants}) != len(self.participants):
            raise ValueError("A member takes part in a session once")

    @property
    def valid(self) -> bool:
        return self.status == "VALID_COMPLETED"

    def fingerprint(self) -> str:
        """Same finalized outcome, same fingerprint: used to recognize a redelivery (AC-30.1)."""
        data = asdict(self)
        canonical = json.dumps(data, sort_keys=True, default=str, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def points_for(outcome: SessionOutcome, result: ParticipantResult) -> int:
    """PointRule: completion points, a timeout deduction, or nothing for an unfinished outcome."""
    if not outcome.valid:
        return 0
    if result.reached_target:
        return result.completion_points
    if outcome.time_limit_reached:
        return -result.timeout_deduction
    return 0


def compare(rule: str, a: ParticipantResult, b: ParticipantResult) -> int:
    """Positive when a wins, negative when b wins, zero for a tie (FR-15.5)."""
    if rule == "MOST_REPETITIONS":
        return (a.repetitions > b.repetitions) - (a.repetitions < b.repetitions)
    if a.target_reached_after_ms is None or b.target_reached_after_ms is None:
        return (a.target_reached_after_ms is not None) - (b.target_reached_after_ms is not None)
    return (a.target_reached_after_ms < b.target_reached_after_ms) - (a.target_reached_after_ms > b.target_reached_after_ms)


@dataclass(frozen=True)
class Receipt:
    session_id: UUID
    status: str
    result: str                      # WINNER, TIE, NO_AUTOMATIC_WINNER or SOLO
    winner_member_id: UUID | None
    points: dict[UUID, int]
    ranked: bool


def evaluate(outcome: SessionOutcome) -> Receipt:
    """AC-30.2 a valid 1v1 has a winner or a tie; AC-30.3 an unfinished one has no automatic winner."""
    points = {p.member_id: points_for(outcome, p) for p in outcome.participants}
    if not outcome.valid:
        return Receipt(outcome.session_id, outcome.status, "NO_AUTOMATIC_WINNER", None, points, outcome.ranked)
    if len(outcome.participants) == 1:
        return Receipt(outcome.session_id, outcome.status, "SOLO", None, points, outcome.ranked)
    a, b = outcome.participants
    order = compare(outcome.winner_rule, a, b)
    if order == 0:
        return Receipt(outcome.session_id, outcome.status, "TIE", None, points, outcome.ranked)
    return Receipt(outcome.session_id, outcome.status, "WINNER", a.member_id if order > 0 else b.member_id,
                   points, outcome.ranked)


@dataclass(frozen=True)
class ApprovedSummary:
    approved_sessions: int
    total_points: int
    wins: int
    last_result_id: UUID
    last_session_at: datetime


@dataclass(frozen=True)
class HistoryEntry:
    session_id: UUID
    status: str
    exercise: str
    challenge_level: int
    reached_target: bool
    delta: int
    created_at: datetime


class OutcomeConflict(Exception):
    """The session was already scored with a different outcome."""


class UnknownSession(Exception):
    """No outcome has been scored for this session."""


# --- US-32: comparable rankings, the shared board and the manager overview --------------------

@dataclass(frozen=True)
class Total:
    member_id: UUID
    display_name: str
    points: int


@dataclass(frozen=True)
class Standing:
    position: int
    member_id: UUID
    display_name: str
    points: int


@dataclass(frozen=True)
class Participation:
    member_id: UUID
    display_name: str
    approved_attempts: int
    points: int


class NotAuthorized(Exception):
    """AC-32.3: the participation overview needs authorized manager access."""


def rank(totals: list[Total]) -> list[Standing]:
    """Published ranking rule (ComparableRanking in domain-java): points high to low; equal points
    share a position (1, 1, 3); the member ID only keeps the display order stable."""
    ordered = sorted(totals, key=lambda t: (-t.points, str(t.member_id)))
    standings: list[Standing] = []
    for i, t in enumerate(ordered):
        tied = i > 0 and ordered[i - 1].points == t.points
        standings.append(Standing(standings[-1].position if tied else i + 1, t.member_id, t.display_name, t.points))
    return standings
