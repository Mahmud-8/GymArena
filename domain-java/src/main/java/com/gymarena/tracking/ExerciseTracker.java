package com.gymarena.tracking;

import java.util.Objects;

/**
 * Control class for "Count full repetitions and report tracking loss" (FR-01, FR-02) for one
 * participant of a session.
 */
public class ExerciseTracker {

    private final String sessionId;
    private final IExerciseCycle cycle;
    private final RepetitionCounter counter;
    private final ReliabilityMonitor monitor;
    private final ISessionNotifier sessionNotifier;
    private final IRepetitionSink repetitionSink;
    private boolean active;
    private boolean reliable = true;
    private boolean attributionCertain = true;

    public ExerciseTracker(String sessionId, IExerciseCycle cycle, RepetitionCounter counter,
                           ReliabilityMonitor monitor, ISessionNotifier sessionNotifier,
                           IRepetitionSink repetitionSink) {
        this.sessionId = Objects.requireNonNull(sessionId, "sessionId");
        this.cycle = Objects.requireNonNull(cycle);
        this.counter = Objects.requireNonNull(counter);
        this.monitor = Objects.requireNonNull(monitor);
        this.sessionNotifier = Objects.requireNonNull(sessionNotifier);
        this.repetitionSink = Objects.requireNonNull(repetitionSink);
    }

    /** Session Management started or resumed counting. */
    public void resumeCounting() {
        active = true;
    }

    /** Session Management paused counting: the unfinished cycle is discarded (FR-02.4). */
    public void pauseCounting() {
        active = false;
        counter.discardPartialCycle();
    }

    /**
     * AC-03.2: the two participants exchanged positions, so this position's member is no longer
     * certain. The unfinished cycle is dropped and Session Management is told once; no frame is
     * counted until the assignments are confirmed again.
     */
    public void onPositionsExchanged() {
        if (attributionCertain) {
            attributionCertain = false;
            counter.discardPartialCycle();
            sessionNotifier.attributionUncertain(sessionId, counter.getPosition());
        }
    }

    /** Session Management confirmed who stands at this position again (FR-06.3). */
    public void confirmAttribution() {
        attributionCertain = true;
    }

    /** Message 1: one pose frame for this participant. */
    public void onFrame(PoseFrame frame) {
        if (!attributionCertain) {
            return;                                                            // AC-03.2: never guess
        }
        boolean nowReliable = monitor.isReliable(frame);                       // 1.1
        if (!nowReliable) {
            if (reliable) {
                reliable = false;
                counter.discardPartialCycle();                                 // 1.2
                sessionNotifier.trackingLost(sessionId, counter.getPosition());  // 1.3
            }
            return;
        }
        if (!reliable) {
            reliable = true;
            sessionNotifier.trackingRestored(sessionId, counter.getPosition());  // 1.3 (restored)
        }
        if (!active) {
            return;                                                            // FR-02.5
        }
        CyclePhase phase = cycle.phaseOf(frame);                               // 1.4
        if (counter.accept(phase)) {                                           // 1.5
            repetitionSink.repetitionAccepted(new RepetitionEvent(sessionId,   // 1.6
                    counter.getMemberId(), counter.getPosition(), counter.getAcceptedRepetitions(),
                    frame.capturedAt()));
        }
    }

    public boolean isActive() { return active; }
    public boolean isReliable() { return reliable && attributionCertain; }
    public int getAcceptedRepetitions() { return counter.getAcceptedRepetitions(); }
}
