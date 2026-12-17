"""IMembership use cases: record memberships, renew them once, and publish the renewal feed."""
from typing import Protocol
from uuid import UUID

from domain.models import (
    Membership, MembershipConflict, MembershipNotFound, Renewal, RenewalConflict, RenewalEvent, StaleRenewal,
)


class IMembershipStore(Protocol):
    def insert(self, membership: Membership) -> tuple[Membership, bool]: ...
    def find(self, member_id: UUID) -> Membership | None: ...
    def renew(self, renewal: Renewal) -> tuple[Membership, RenewalEvent, bool]: ...
    def renewals(self, after: int, limit: int) -> list[RenewalEvent]: ...


class MembershipService:
    def __init__(self, store: IMembershipStore):
        self.store = store

    def record(self, membership: Membership) -> tuple[Membership, bool]:
        """A repeated identical request returns the stored membership; different terms conflict."""
        stored, created = self.store.insert(membership)
        if not created and not stored.same_terms(membership):
            raise MembershipConflict
        return stored, created

    def current(self, member_id: UUID) -> Membership:
        membership = self.store.find(member_id)
        if membership is None:
            raise MembershipNotFound
        return membership

    def renew(self, renewal: Renewal) -> tuple[Membership, RenewalEvent, bool]:
        """FR-03: the store checks the current expiry and writes record, membership and event together.

        Raises StaleRenewal when the expiry moved since the request was prepared, and
        RenewalConflict when the renewal ID was used for different dates.
        """
        return self.store.renew(renewal)

    def renewals(self, after: int, limit: int) -> list[RenewalEvent]:
        return self.store.renewals(after, limit)


__all__ = ["MembershipService", "IMembershipStore", "MembershipConflict", "MembershipNotFound",
           "StaleRenewal", "RenewalConflict"]
