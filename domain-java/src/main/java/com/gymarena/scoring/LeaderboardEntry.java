package com.gymarena.scoring;

import java.util.Objects;

/** One member's row on the shared leaderboard (FR-16.5, FR-16.6). */
public class LeaderboardEntry {

    private final String memberId;
    private int points;

    private LeaderboardEntry(String memberId, int points) {
        this.memberId = Objects.requireNonNull(memberId, "memberId");
        this.points = points;
    }

    /** FR-16.5: a newly registered member starts with zero points. */
    public static LeaderboardEntry initial(String memberId) {
        return new LeaderboardEntry(memberId, 0);
    }

    public static LeaderboardEntry restore(String memberId, int points) {
        return new LeaderboardEntry(memberId, points);
    }

    public void apply(int delta) {
        points += delta;
    }

    public String getMemberId() { return memberId; }
    public int getPoints() { return points; }
}
