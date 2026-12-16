package com.gymarena.scoring;

import java.time.Duration;
import java.util.Objects;

/**
 * One participant's frozen rules and result in a finalized session. {@code targetReachedAfter} is
 * the active time at which the target was reached, or null when it was not reached.
 */
public record ParticipantResult(String memberId, int repetitions, int target, int completionPoints,
                                int timeoutDeduction, Duration targetReachedAfter) {

    public ParticipantResult {
        Objects.requireNonNull(memberId, "memberId");
        if (repetitions < 0 || target <= 0 || completionPoints < 0 || timeoutDeduction < 0) {
            throw new IllegalArgumentException("Invalid participant result for " + memberId);
        }
    }

    public boolean reachedTarget() {
        return repetitions >= target;
    }
}
