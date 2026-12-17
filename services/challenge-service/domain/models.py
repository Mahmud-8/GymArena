"""Assessed levels, approved challenge rules and adaptation (FR-13, FR-14).

The rules match the Java domain model (com.gymarena.challenge): only trainer-approved rule
versions are assigned, and adaptation moves at most one level from the trainer-approved level,
based only on valid completed results.
"""
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

# Two consecutive valid results at the current level that all reach (or all miss) the target
# justify one step up (or down).
STREAK = 2
# Adaptation stays within one level of the level the trainer approved.
MAX_STEP = 1


@dataclass(frozen=True)
class RuleVersion:
    rule_version_id: UUID
    exercise: str
    level: int
    target_repetitions: int
    active_limit_ms: int
    reward_points: int
    timeout_deduction: int
    winner_rule: str


@dataclass(frozen=True)
class LevelApproval:
    approval_id: UUID
    member_id: UUID
    exercise: str
    approved_level: int
    approved_at: datetime


@dataclass(frozen=True)
class Result:
    """One scored attempt from Score Management (the approved history)."""
    session_id: UUID
    status: str
    challenge_level: int
    reached_target: bool


@dataclass(frozen=True)
class Adaptation:
    level: int
    direction: str          # UP, DOWN or NONE
    reason: str


def adapt(approval: LevelApproval, current_level: int, history: list[Result], approved_levels: set[int]) -> Adaptation:
    """AC-27.2 change only within trainer-approved bounds; AC-27.3 ignore unfinished attempts.

    ``history`` is most recent first. Incomplete, stopped (faulted or discomfort) attempts and
    results at other levels never move the level.
    """
    valid = [r for r in history if r.status == "VALID_COMPLETED" and r.challenge_level == current_level][:STREAK]
    if len(valid) < STREAK:
        return Adaptation(current_level, "NONE", "Not enough valid completed results at this level yet.")
    low, high = max(1, approval.approved_level - MAX_STEP), approval.approved_level + MAX_STEP
    if all(r.reached_target for r in valid):
        step, direction, why = 1, "UP", "reached the target"
    elif not any(r.reached_target for r in valid):
        step, direction, why = -1, "DOWN", "missed the target"
    else:
        return Adaptation(current_level, "NONE", "Recent valid results are mixed; the target stays.")
    proposed = current_level + step
    if not low <= proposed <= high or proposed not in approved_levels:
        return Adaptation(current_level, "NONE", f"The last {STREAK} valid results {why}, but level {proposed} "
                                                 "is outside the trainer-approved bounds.")
    return Adaptation(proposed, direction, f"The last {STREAK} valid results {why}.")


@dataclass(frozen=True)
class Assignment:
    assignment_id: UUID
    member_id: UUID
    rule: RuleVersion
    basis_approval_id: UUID
    adaptation: Adaptation
    assigned_at: datetime | None = None


class NoApprovedLevel(Exception):
    """A trainer has not approved a level for this member and exercise."""


class NoApprovedRule(Exception):
    """No approved rule version exists for that exercise and level."""
