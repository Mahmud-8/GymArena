"""Scale readings and weight history (US-19, US-20, FR-10): the same rules as WeightReading in domain-java.

A reading is PENDING_CONFIRMATION until the measured member confirms it (CONFIRMED, saved as a
timestamped measurement) or rejects it (DISCARDED, nothing saved). An unavailable scale or an
invalid reading creates nothing, so the last accepted measurement stays as it was.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

MIN_KG = Decimal("20")
MAX_KG = Decimal("300")


class ScaleUnavailable(Exception):
    """AC-20.2: the scale is not connected or did not answer."""


class InvalidScaleReading(ValueError):
    """AC-20.2 / FR-10.4: the reading was not stable or is outside the supported range."""


class ReadingNotPending(Exception):
    """The reading was already confirmed or rejected."""


@dataclass(frozen=True)
class ScaleReading:
    """Raw value the scale supplies through IScaleInput (FR-10.1)."""
    connected: bool
    weight_kg: Decimal | None
    stable: bool
    read_at: datetime

    def accepted_weight(self) -> Decimal:
        if not self.connected or self.weight_kg is None:
            raise ScaleUnavailable
        if not self.stable or not MIN_KG <= self.weight_kg <= MAX_KG:
            raise InvalidScaleReading
        return self.weight_kg.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


@dataclass
class WeightReading:
    reading_id: UUID
    member_id: UUID
    weight_kg: Decimal
    read_at: datetime
    status: str = "PENDING_CONFIRMATION"
    decided_at: datetime | None = None

    def confirm(self, member_id: UUID, now: datetime):
        """AC-19.2: only the measured member confirms; the time is stamped."""
        self._decide(member_id, "CONFIRMED", now)

    def reject(self, member_id: UUID, now: datetime):
        """AC-19.2: rejecting saves nothing."""
        self._decide(member_id, "DISCARDED", now)

    def _decide(self, member_id: UUID, status: str, now: datetime):
        if member_id != self.member_id:
            raise PermissionError("Only the measured member can decide on this reading.")
        if self.status != "PENDING_CONFIRMATION":
            raise ReadingNotPending
        self.status, self.decided_at = status, now


@dataclass(frozen=True)
class Measurement:
    measurement_id: UUID
    weight_kg: Decimal
    captured_at: datetime
    confirmed_at: datetime
