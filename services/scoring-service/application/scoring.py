"""IScoring use cases: score finalized outcomes once (US-30) and report approved activity."""
from typing import Protocol
from uuid import UUID

from domain.models import ApprovedSummary, HistoryEntry, Receipt, SessionOutcome, UnknownSession, evaluate


class IScoringStore(Protocol):
    def apply(self, outcome: SessionOutcome, receipt: Receipt, fingerprint: str) -> tuple[Receipt, bool]: ...
    def receipt(self, session_id: UUID) -> Receipt | None: ...
    def summary(self, member_id: UUID) -> ApprovedSummary | None: ...
    def history(self, member_id: UUID, exercise: str, limit: int) -> list[HistoryEntry]: ...
    def leaderboard(self, limit: int) -> list[dict]: ...


class ScoringService:
    def __init__(self, store: IScoringStore):
        self.store = store

    def record(self, outcome: SessionOutcome) -> tuple[Receipt, bool]:
        """AC-30.1: a redelivered or replayed outcome returns the stored receipt and changes no balance.

        Raises OutcomeConflict when the session was scored with a different outcome.
        """
        return self.store.apply(outcome, evaluate(outcome), outcome.fingerprint())

    def result(self, session_id: UUID) -> Receipt:
        receipt = self.store.receipt(session_id)
        if receipt is None:
            raise UnknownSession
        return receipt

    def approved_summary(self, member_id: UUID) -> ApprovedSummary | None:
        """Only valid completed outcomes count as approved activity (used by follow-up, US-16)."""
        return self.store.summary(member_id)

    def history(self, member_id: UUID, exercise: str, limit: int = 10) -> list[HistoryEntry]:
        return self.store.history(member_id, exercise, limit)

    def leaderboard(self, limit: int = 20) -> list[dict]:
        return self.store.leaderboard(limit)
