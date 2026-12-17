"""Repetition counting, tracking reliability and movement cues (FR-01, FR-02).

The rules mirror the Java domain model (com.gymarena.tracking): a counter moves
WAITING_FOR_START -START-> CYCLE_STARTED -END-> END_REACHED -START/count-> CYCLE_STARTED,
and pausing or losing tracking discards an unfinished cycle without counting it.
"""
from dataclasses import dataclass, field, replace
from enum import Enum
from uuid import UUID

EXERCISES = ("SQUAT", "JUMPING_JACK")
FEATURES = ("knee_angle", "arms_up", "feet_apart")

# A cue is a correction, so it needs clearer evidence than counting does (AC-02.2).
CUE_MIN_VISIBILITY = 0.80
# A squat that went below this knee angle but never reached the bottom phase was too shallow.
SHALLOW_SQUAT_ANGLE = 140.0


class Phase(str, Enum):
    START = "START"
    END = "END"
    BETWEEN = "BETWEEN"


class CounterState(str, Enum):
    WAITING_FOR_START = "WAITING_FOR_START"
    CYCLE_STARTED = "CYCLE_STARTED"
    END_REACHED = "END_REACHED"


class Event(str, Enum):
    """Diagnostic events, stored as tracking_diagnostics.reason_code."""
    TRACKING_LOST = "TRACKING_LOST"
    TRACKING_RESTORED = "TRACKING_RESTORED"
    PARTIAL_DISCARDED = "PARTIAL_DISCARDED"
    SESSION_RELIABLE = "SESSION_RELIABLE"
    COUNTING_PAUSED = "COUNTING_PAUSED"
    COUNTING_RESUMED = "COUNTING_RESUMED"


@dataclass(frozen=True)
class PoseFrame:
    """Pose features extracted from one camera frame for one assigned position."""
    knee_angle: float
    arms_up: bool
    feet_apart: bool
    visibility: float

    def __post_init__(self):
        if not 0 <= self.visibility <= 1:
            raise ValueError("visibility must be between 0 and 1")
        if not 0 <= self.knee_angle <= 180:
            raise ValueError("knee_angle must be between 0 and 180 degrees")

    def feature(self, name: str) -> float:
        return float(getattr(self, name))


@dataclass(frozen=True)
class PhaseRule:
    """One row of phase_rules: feature <comparison> threshold must hold for the phase."""
    phase: Phase
    feature_name: str
    comparison: str
    threshold: float

    def __post_init__(self):
        if self.phase is Phase.BETWEEN or self.feature_name not in FEATURES or self.comparison not in ("LE", "GE"):
            raise ValueError("Unsupported phase rule")

    def holds(self, frame: PoseFrame) -> bool:
        value = frame.feature(self.feature_name)
        return value <= self.threshold if self.comparison == "LE" else value >= self.threshold


@dataclass(frozen=True)
class ExerciseConfig:
    """A versioned exercise definition (exercise_configs + phase_rules)."""
    exercise: str
    version: int
    min_visibility: float
    rules: tuple[PhaseRule, ...]

    def phase_of(self, frame: PoseFrame) -> Phase:
        for phase in (Phase.START, Phase.END):
            rules = [r for r in self.rules if r.phase is phase]
            if rules and all(r.holds(frame) for r in rules):
                return phase
        return Phase.BETWEEN


# Same thresholds as SquatCycle and JumpingJackCycle in the Java domain, and as the seed rows.
DEFAULT_CONFIGS = {
    "SQUAT": ExerciseConfig("SQUAT", 1, 0.60, (
        PhaseRule(Phase.START, "knee_angle", "GE", 160),
        PhaseRule(Phase.END, "knee_angle", "LE", 90),
    )),
    "JUMPING_JACK": ExerciseConfig("JUMPING_JACK", 1, 0.60, (
        PhaseRule(Phase.START, "arms_up", "LE", 0), PhaseRule(Phase.START, "feet_apart", "LE", 0),
        PhaseRule(Phase.END, "arms_up", "GE", 1), PhaseRule(Phase.END, "feet_apart", "GE", 1),
    )),
}


@dataclass(frozen=True)
class Cue:
    code: str
    text: str


SQUAT_DEPTH = Cue("SQUAT_DEPTH", "Go lower: bend your knees to about 90 degrees before standing up.")
ARMS_UP = Cue("ARMS_UP", "Raise your arms above your head while your feet are apart.")


@dataclass(frozen=True)
class TrackingStream:
    """Counting state of one participant position in one session."""
    session_id: UUID
    position: int
    member_id: UUID
    exercise: str
    counter_state: CounterState = CounterState.WAITING_FOR_START
    accepted_count: int = 0
    active: bool = False
    reliable: bool = True
    cycle_min_angle: float | None = None
    last_cue: str | None = None

    def discard_partial(self) -> tuple["TrackingStream", list[Event]]:
        partial = self.counter_state is not CounterState.WAITING_FOR_START
        stream = replace(self, counter_state=CounterState.WAITING_FOR_START, cycle_min_angle=None)
        return stream, [Event.PARTIAL_DISCARDED] if partial else []


@dataclass(frozen=True)
class FrameResult:
    stream: TrackingStream
    repetition_accepted: bool = False
    cue: Cue | None = None
    events: list[Event] = field(default_factory=list)


def cue_for(stream: TrackingStream, frame: PoseFrame, phase: Phase) -> Cue | None:
    """AC-02.2: a configured cue appears only when the evidence is clear enough."""
    if frame.visibility < CUE_MIN_VISIBILITY:
        return None
    if stream.exercise == "SQUAT":
        dipped = stream.cycle_min_angle is not None and stream.cycle_min_angle < SHALLOW_SQUAT_ANGLE
        if stream.counter_state is CounterState.CYCLE_STARTED and phase is Phase.START and dipped:
            return SQUAT_DEPTH
        return None
    if frame.feet_apart and not frame.arms_up:
        return ARMS_UP
    return None


def apply_frame(stream: TrackingStream, frame: PoseFrame, config: ExerciseConfig) -> FrameResult:
    """One pose frame for one participant: the same steps as ExerciseTracker.onFrame."""
    events: list[Event] = []
    if frame.visibility < config.min_visibility:
        if not stream.reliable:
            return FrameResult(stream)
        stream, discarded = replace(stream, reliable=False).discard_partial()
        return FrameResult(stream, events=[Event.TRACKING_LOST, *discarded])
    if not stream.reliable:
        stream = replace(stream, reliable=True)
        events.append(Event.TRACKING_RESTORED)
    if not stream.active:
        return FrameResult(stream, events=events)          # AC-04.2: counting waits for resume

    phase = config.phase_of(frame)
    cue = cue_for(stream, frame, phase)
    state, count, counted = stream.counter_state, stream.accepted_count, False
    if state is CounterState.WAITING_FOR_START and phase is Phase.START:
        state = CounterState.CYCLE_STARTED
    elif state is CounterState.CYCLE_STARTED and phase is Phase.END:
        state = CounterState.END_REACHED
    elif state is CounterState.END_REACHED and phase is Phase.START:
        state, count, counted = CounterState.CYCLE_STARTED, count + 1, True

    if phase is Phase.START:
        lowest = None                                       # a new cycle starts from standing
    else:
        lowest = frame.knee_angle if stream.cycle_min_angle is None else min(stream.cycle_min_angle, frame.knee_angle)
    stream = replace(stream, counter_state=state, accepted_count=count, cycle_min_angle=lowest,
                     last_cue=cue.code if cue else stream.last_cue)
    return FrameResult(stream, counted, cue, events)


def pause(stream: TrackingStream) -> tuple[TrackingStream, list[Event]]:
    """AC-04.1: pausing drops the unfinished cycle, so no repetition is accepted while paused."""
    stream, events = replace(stream, active=False).discard_partial()
    return stream, events


def resume(stream: TrackingStream) -> TrackingStream:
    return replace(stream, active=True)


class StreamConflict(Exception):
    """The position is already assigned to another member or exercise."""


class UnknownStream(Exception):
    """No participant is assigned to that session position."""


class NotReliable(Exception):
    """Counting cannot resume until every assigned position is tracked again."""
