"""IScoring use cases: score finalized outcomes once (US-30), report approved activity, and rank
comparable results for the shared board and the manager overview (US-32)."""
from typing import Protocol
from uuid import UUID

from domain.models import (
    ApprovedSummary, HistoryEntry, NotAuthorized, Participation, Receipt, SessionOutcome, Standing, Total,
    UnknownSession, evaluate, rank,
)


class IScoringStore(Protocol):
    def apply(self, outcome: SessionOutcome, receipt: Receipt, fingerprint: str) -> tuple[Receipt, bool]: ...
    def receipt(self, session_id: UUID) -> Receipt | None: ...
    def summary(self, member_id: UUID) -> ApprovedSummary | None: ...
    def history(self, member_id: UUID, exercise: str, limit: int) -> list[HistoryEntry]: ...
    def leaderboard(self, limit: int) -> list[dict]: ...
    def comparable_totals(self, exercise: str, level: int) -> list[Total]: ...
    def board(self) -> tuple[int, list[Total]]: ...
    def participation(self) -> list[Participation]: ...
    def registration_cursor(self) -> int: ...
    def add_registrations(self, events: list[dict], next_cursor: int) -> int: ...


class IRegistrationFeed(Protocol):
    def events(self, after: int, limit: int) -> dict: ...


class IStaffCheck(Protocol):
    def is_staff(self, key: str) -> bool: ...


class ScoringService:
    def __init__(self, store: IScoringStore, feed: IRegistrationFeed | None = None, staff: IStaffCheck | None = None):
        self.store, self.feed, self.staff = store, feed, staff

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

    # --- US-32 ----------------------------------------------------------------------------------
    def rankings(self, exercise: str, level: int) -> list[Standing]:
        """AC-32.1/32.2: one exercise and level, from ranked valid results only."""
        return rank(self.store.comparable_totals(exercise, level))

    def board(self) -> tuple[int, list[Standing]]:
        """AC-32.5/32.10: the latest committed standings with the version that produced them."""
        version, totals = self.store.board()
        return version, rank(totals)

    def participation(self, staff_key: str) -> tuple[list[Participation], list[Standing]]:
        """AC-32.3: approved participation and the current standings, for authorized managers only."""
        if self.staff is None or not staff_key or not self.staff.is_staff(staff_key):
            raise NotAuthorized
        return self.store.participation(), self.board()[1]

    def sync_registrations(self, batch: int = 100, rounds: int = 10) -> int:
        """AC-32.4: each committed registration adds one zero-point entry to the shared board."""
        if self.feed is None:
            return 0
        added = 0
        for _ in range(rounds):
            page = self.feed.events(self.store.registration_cursor(), batch)
            if page["events"]:
                added += self.store.add_registrations(page["events"], page["next_cursor"])
            if not page["has_more"]:
                break
        return added
