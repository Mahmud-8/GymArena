package com.gymarena.session;

import java.time.Duration;
import java.util.List;
import java.util.Objects;

/**
 * Outcome record of a closed attempt (AC-12.3, FR-06.6): members and their counts, active time,
 * the interruption reason (null when none) and validity. Only COMPLETED attempts are valid.
 */
public record SessionRecord(String sessionId, SessionStatus status, List<Count> counts, Duration activeTime,
                            InterruptionReason interruptionReason, boolean valid) {

    public SessionRecord {
        Objects.requireNonNull(sessionId, "sessionId");
        Objects.requireNonNull(status, "status");
        Objects.requireNonNull(activeTime, "activeTime");
        counts = List.copyOf(counts);
    }

    /** One member's accepted repetitions. */
    public record Count(String memberId, int repetitions) {
    }
}
