package com.gymarena.tracking;

/** Receiver of accepted repetition events (IExerciseTracking feed to Session Management). */
public interface IRepetitionSink {
    void repetitionAccepted(RepetitionEvent event);
}
