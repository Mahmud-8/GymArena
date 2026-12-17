package com.gymarena.scoring;

import java.util.Objects;

/**
 * One scored attempt of one member as recorded by Scoring (AC-32.1, AC-32.2): the exercise and
 * level it was played at, the points it gave, its final status and whether it was ranked.
 */
public record ApprovedResult(String sessionId, String memberId, String exercise, int level, int points,
                             OutcomeStatus status, boolean ranked) {

    public ApprovedResult {
        Objects.requireNonNull(sessionId, "sessionId");
        Objects.requireNonNull(memberId, "memberId");
        Objects.requireNonNull(exercise, "exercise");
        Objects.requireNonNull(status, "status");
        if (level < 1) {
            throw new IllegalArgumentException("level must be at least 1");
        }
    }

    /** AC-32.2: only completed, ranked (not practice) attempts count towards standings. */
    public boolean countsForRanking() {
        return ranked && status == OutcomeStatus.COMPLETED;
    }
}
