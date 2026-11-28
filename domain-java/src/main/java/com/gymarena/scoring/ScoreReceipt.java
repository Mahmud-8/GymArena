package com.gymarena.scoring;

import java.util.Map;
import java.util.Optional;

/**
 * Result of processing one session: the points change per member and the 1v1 decision (winner
 * member id, or tie). Practice sessions have points but never change the leaderboard (FR-16.3).
 */
public record ScoreReceipt(String sessionId, Map<String, Integer> pointsByMember, Optional<String> winnerId,
                           boolean tie) {

    public ScoreReceipt {
        pointsByMember = Map.copyOf(pointsByMember);
    }
}
