package com.gymarena.tracking;

import java.time.Instant;

/** Test fixtures: one participant (Omar, LEFT position) in session SES-1001 doing squats. */
final class TrackingFixtures {

    static final String SESSION_ID = "SES-1001";
    static final String OMAR = "MBR-0042";
    static final String LEFT = "LEFT";
    static final Instant T0 = Instant.parse("2026-11-22T10:00:00Z");

    private TrackingFixtures() {
    }

    static Instant at(int second) {
        return T0.plusSeconds(second);
    }

    /** Standing, knee angle 170 degrees, clearly visible. */
    static PoseFrame standing(int second) {
        return new PoseFrame(LEFT, 170, false, false, 0.95, at(second));
    }

    /** Bottom of the squat, knee angle 85 degrees. */
    static PoseFrame bottom(int second) {
        return new PoseFrame(LEFT, 85, false, false, 0.95, at(second));
    }

    /** Half squat, knee angle 120 degrees (never reaches the bottom). */
    static PoseFrame half(int second) {
        return new PoseFrame(LEFT, 120, false, false, 0.95, at(second));
    }

    /** Participant partly out of the camera view: visibility 0.30. */
    static PoseFrame hidden(int second) {
        return new PoseFrame(LEFT, 170, false, false, 0.30, at(second));
    }

    static PoseFrame jackClosed(int second) {
        return new PoseFrame(LEFT, 175, false, false, 0.95, at(second));
    }

    static PoseFrame jackOpen(int second) {
        return new PoseFrame(LEFT, 175, true, true, 0.95, at(second));
    }

    static ReliabilityMonitor monitor() {
        return new ReliabilityMonitor(0.6);
    }

    static RepetitionCounter omarCounter() {
        return new RepetitionCounter(OMAR, LEFT);
    }
}
