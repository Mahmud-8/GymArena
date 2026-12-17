"""IExerciseTracking use cases (US-02, US-04) through a narrow tracking-store port.

Every change runs inside ``store.change(session_id, ...)``: the store loads and locks all
positions of that session, the use case decides, and the store saves the changed streams,
the diagnostics and the accepted repetitions in one transaction. Replicas therefore share
one consistent counter per position.
"""
from dataclasses import dataclass, field
from typing import Callable, Protocol
from uuid import UUID

from domain.models import (
    DEFAULT_CONFIGS, Event, ExerciseConfig, FrameResult, NotReliable, PoseFrame, StreamConflict,
    TrackingStream, UnknownStream, apply_frame, pause, resume,
)


@dataclass
class Change:
    """What one use case changed inside a session transaction."""
    streams: dict[int, TrackingStream]
    saved: dict[int, TrackingStream] = field(default_factory=dict)
    events: list[tuple[int | None, Event]] = field(default_factory=list)
    repetitions: list[TrackingStream] = field(default_factory=list)

    def save(self, stream: TrackingStream, events=()):
        self.streams[stream.position] = stream
        self.saved[stream.position] = stream
        self.events.extend((stream.position, e) for e in events)


@dataclass(frozen=True)
class SessionSnapshot:
    session_id: UUID
    streams: list[TrackingStream]
    diagnostics: list[dict]

    @property
    def active(self) -> bool:
        return any(s.active for s in self.streams)

    @property
    def all_reliable(self) -> bool:
        return all(s.reliable for s in self.streams)


class ITrackingStore(Protocol):
    def change(self, session_id: UUID, decide: Callable[[Change], object]) -> object: ...
    def config(self, exercise: str) -> ExerciseConfig | None: ...
    def snapshot(self, session_id: UUID, limit: int) -> SessionSnapshot: ...


class TrackingService:
    def __init__(self, store: ITrackingStore, on_repetition: Callable[[TrackingStream], None] = lambda s: None):
        self.store = store
        self.on_repetition = on_repetition

    def _config(self, exercise: str) -> ExerciseConfig:
        return self.store.config(exercise) or DEFAULT_CONFIGS[exercise]

    def assign(self, session_id: UUID, position: int, member_id: UUID, exercise: str) -> tuple[TrackingStream, bool]:
        """Assign a member to a session position; repeating the same assignment is harmless."""
        def decide(change: Change):
            current = change.streams.get(position)
            if current is not None:
                if current.member_id != member_id or current.exercise != exercise:
                    raise StreamConflict
                return current, False
            if any(s.member_id == member_id for s in change.streams.values()):
                raise StreamConflict
            stream = TrackingStream(session_id, position, member_id, exercise)
            change.save(stream)
            return stream, True
        return self.store.change(session_id, decide)

    def submit_frame(self, session_id: UUID, position: int, frame: PoseFrame) -> FrameResult:
        """US-02 / US-04: count, cue and reliability for one participant only (AC-02.1)."""
        def decide(change: Change):
            stream = change.streams.get(position)
            if stream is None:
                raise UnknownStream
            result = apply_frame(stream, frame, self._config(stream.exercise))
            events = list(result.events)
            if Event.TRACKING_RESTORED in events and all(
                    s.reliable for p, s in change.streams.items() if p != position):
                events.append(Event.SESSION_RELIABLE)                       # AC-04.2
            change.save(result.stream, events)
            if result.repetition_accepted:
                change.repetitions.append(result.stream)
            return FrameResult(result.stream, result.repetition_accepted, result.cue, events)
        result = self.store.change(session_id, decide)
        if result.repetition_accepted:
            self.on_repetition(result.stream)
        return result

    def pause(self, session_id: UUID) -> list[Event]:
        """Session control paused counting: every unfinished cycle is discarded (AC-04.1)."""
        def decide(change: Change):
            if not change.streams:
                raise UnknownStream
            reported = [Event.COUNTING_PAUSED]
            change.events.append((None, Event.COUNTING_PAUSED))
            for stream in list(change.streams.values()):
                paused, events = pause(stream)
                change.save(paused, events)
                reported.extend(events)
            return reported
        return self.store.change(session_id, decide)

    def resume(self, session_id: UUID) -> list[Event]:
        """Counting resumes only when every assigned position is tracked (AC-04.2)."""
        def decide(change: Change):
            if not change.streams:
                raise UnknownStream
            if not all(s.reliable for s in change.streams.values()):
                raise NotReliable
            for stream in list(change.streams.values()):
                change.save(resume(stream))
            change.events.append((None, Event.COUNTING_RESUMED))
            return [Event.COUNTING_RESUMED]
        return self.store.change(session_id, decide)

    def session(self, session_id: UUID, limit: int = 12) -> SessionSnapshot:
        snapshot = self.store.snapshot(session_id, limit)
        if not snapshot.streams:
            raise UnknownStream
        return snapshot
