"""IChallenge use cases: trainer assessment and the next approved challenge (US-27)."""
from typing import Protocol
from uuid import UUID, uuid4

from domain.models import Assignment, LevelApproval, NoApprovedLevel, NoApprovedRule, Result, RuleVersion, adapt


class IChallengeStore(Protocol):
    def approved_rules(self, exercise: str) -> dict[int, RuleVersion]: ...
    def record_assessment(self, member_id: UUID, exercise: str, observed_repetitions: int, active_ms: int,
                          trainer_id: UUID, approved_level: int) -> LevelApproval: ...
    def current_approval(self, member_id: UUID, exercise: str) -> LevelApproval | None: ...
    def last_assignment(self, member_id: UUID, exercise: str) -> Assignment | None: ...
    def save_assignment(self, assignment: Assignment) -> Assignment: ...


class IApprovedHistory(Protocol):
    def results(self, member_id: UUID, exercise: str) -> list[Result]: ...


class ChallengeService:
    def __init__(self, store: IChallengeStore, history: IApprovedHistory):
        self.store, self.history = store, history

    def rules(self, exercise: str) -> list[RuleVersion]:
        return sorted(self.store.approved_rules(exercise).values(), key=lambda r: r.level)

    def assess(self, member_id: UUID, exercise: str, observed_repetitions: int, active_ms: int,
               trainer_id: UUID, approved_level: int) -> LevelApproval:
        """A trainer observes the member and approves a level that has approved rules."""
        if approved_level not in self.store.approved_rules(exercise):
            raise NoApprovedRule
        return self.store.record_assessment(member_id, exercise, observed_repetitions, active_ms, trainer_id,
                                            approved_level)

    def next_challenge(self, member_id: UUID, exercise: str) -> Assignment:
        """AC-27.1: an approved target for the confirmed level, with no registration repeated."""
        approval = self.store.current_approval(member_id, exercise)
        if approval is None:
            raise NoApprovedLevel
        rules = self.store.approved_rules(exercise)
        previous = self.store.last_assignment(member_id, exercise)
        current = previous.rule.level if previous and previous.basis_approval_id == approval.approval_id \
            else approval.approved_level
        adaptation = adapt(approval, current, self.history.results(member_id, exercise), set(rules))
        rule = rules.get(adaptation.level)
        if rule is None:
            raise NoApprovedRule
        return self.store.save_assignment(Assignment(uuid4(), member_id, rule, approval.approval_id, adaptation))
