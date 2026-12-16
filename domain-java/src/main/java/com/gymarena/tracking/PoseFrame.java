package com.gymarena.tracking;

import java.time.Instant;
import java.util.Objects;

/** Pose data extracted from one camera frame for one assigned position (FR-01, FR-02.1). */
public record PoseFrame(String position, double kneeAngle, boolean armsUp, boolean feetApart,
                        double visibility, Instant capturedAt) {

    public PoseFrame {
        Objects.requireNonNull(position, "position");
        Objects.requireNonNull(capturedAt, "capturedAt");
        if (visibility < 0 || visibility > 1) {
            throw new IllegalArgumentException("visibility must be between 0 and 1");
        }
    }
}
