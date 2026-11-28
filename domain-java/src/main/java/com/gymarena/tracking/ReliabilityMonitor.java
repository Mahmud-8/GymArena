package com.gymarena.tracking;

/** Decides whether a participant can be tracked from the pose visibility (FR-02.1). */
public class ReliabilityMonitor {

    private final double minVisibility;

    public ReliabilityMonitor(double minVisibility) {
        if (minVisibility <= 0 || minVisibility > 1) {
            throw new IllegalArgumentException("minVisibility must be in (0, 1]");
        }
        this.minVisibility = minVisibility;
    }

    public boolean isReliable(PoseFrame frame) {
        return frame.visibility() >= minVisibility;
    }
}
