package com.gymarena.scoring;

import java.util.List;
import java.util.Objects;

/** Finalized session outcome used for scoring (FR-06.6 / FR-15). */
public record SessionOutcome(String sessionId, OutcomeStatus status, boolean ranked, boolean timeLimitReached,
                             WinnerRule winnerRule, List<ParticipantResult> participants) {

    public SessionOutcome {
        Objects.requireNonNull(sessionId, "sessionId");
        Objects.requireNonNull(status, "status");
        Objects.requireNonNull(winnerRule, "winnerRule");
        if (participants == null || participants.isEmpty() || participants.size() > 2) {
            throw new IllegalArgumentException("A session has one or two participants");
        }
        participants = List.copyOf(participants);
    }

    public boolean isOneVsOne() {
        return participants.size() == 2;
    }
}
