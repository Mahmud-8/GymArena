package com.gymarena.scoring;

import java.util.List;

/** AC-32.3: manager view with every member's approved participation and the current standings. */
public record ParticipationSummary(List<MemberParticipation> members, List<LeaderboardEntry> standings) {

    public ParticipationSummary {
        members = List.copyOf(members);
        standings = List.copyOf(standings);
    }

    /** Approved (counted) attempts and the points they gave for one member. */
    public record MemberParticipation(String memberId, int approvedAttempts, int points) {
    }
}
