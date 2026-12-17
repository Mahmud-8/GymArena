"""FR-10 use cases: capture, confirm or reject a scale reading and read the weight history."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, Protocol
from uuid import UUID, uuid4

from domain.measurements import Measurement, ScaleReading, WeightReading


class IMeasurementStore(Protocol):
    def save_reading(self, reading: WeightReading) -> WeightReading: ...
    def change_reading(self, reading_id: UUID, decide: Callable[[WeightReading], object]) -> WeightReading | None: ...
    def history(self, member_id: UUID, limit: int) -> list[Measurement]: ...


class UnknownReading(Exception):
    """No pending reading with that id belongs to this member; nothing is disclosed about others."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class MeasurementService:
    def __init__(self, store: IMeasurementStore, clock: Callable[[], datetime] = utc_now):
        self.store, self.clock = store, clock

    def capture(self, member_id: UUID, raw: ScaleReading) -> WeightReading:
        """AC-19.1: a stable kilogram reading is shown for confirmation. AC-20.2: otherwise nothing is stored."""
        return self.store.save_reading(WeightReading(uuid4(), member_id, raw.accepted_weight(), raw.read_at))

    def confirm(self, member_id: UUID, reading_id: UUID) -> WeightReading:
        """AC-19.2: the measurement is saved against the member with its time."""
        return self._decide(member_id, reading_id, lambda r: r.confirm(member_id, self.clock()))

    def reject(self, member_id: UUID, reading_id: UUID) -> WeightReading:
        return self._decide(member_id, reading_id, lambda r: r.reject(member_id, self.clock()))

    def history(self, member_id: UUID, limit: int = 20) -> list[Measurement]:
        """AC-20.1: the latest accepted reading first, then earlier timestamped readings."""
        return self.store.history(member_id, limit)

    def _decide(self, member_id, reading_id, decide):
        def guarded(reading: WeightReading):
            if reading.member_id != member_id:
                raise UnknownReading
            decide(reading)
        reading = self.store.change_reading(reading_id, guarded)
        if reading is None:
            raise UnknownReading
        return reading
