package com.gymarena.tracking;

import java.util.Objects;

/**
 * Counts full movement cycles for one participant (FR-01.1 to FR-01.3, FR-02.4). State diagram:
 * WAITING_FOR_START -START-> CYCLE_STARTED -END-> END_REACHED -START / count++-> CYCLE_STARTED;
 * discardPartialCycle() returns to WAITING_FOR_START without counting.
 */
public class RepetitionCounter {

    private final String memberId;
    private final String position;
    private CounterState state = CounterState.WAITING_FOR_START;
    private int acceptedRepetitions;

    public RepetitionCounter(String memberId, String position) {
        this.memberId = Objects.requireNonNull(memberId, "memberId");
        this.position = Objects.requireNonNull(position, "position");
    }

    /** Applies the phase of one frame; returns true when it completes a full cycle. */
    public boolean accept(CyclePhase phase) {
        if (state == CounterState.WAITING_FOR_START && phase == CyclePhase.START) {
            state = CounterState.CYCLE_STARTED;
        } else if (state == CounterState.CYCLE_STARTED && phase == CyclePhase.END) {
            state = CounterState.END_REACHED;
        } else if (state == CounterState.END_REACHED && phase == CyclePhase.START) {
            state = CounterState.CYCLE_STARTED;
            acceptedRepetitions++;
            return true;
        }
        return false;
    }

    /** FR-02.4: an unfinished cycle is dropped when the session is paused. */
    public void discardPartialCycle() {
        state = CounterState.WAITING_FOR_START;
    }

    public String getMemberId() { return memberId; }
    public String getPosition() { return position; }
    public CounterState getState() { return state; }
    public int getAcceptedRepetitions() { return acceptedRepetitions; }
}
