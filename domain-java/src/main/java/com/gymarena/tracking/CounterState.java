package com.gymarena.tracking;

/** States of a {@link RepetitionCounter}: where the participant is in the current movement cycle. */
public enum CounterState {
    WAITING_FOR_START,
    CYCLE_STARTED,
    END_REACHED
}
