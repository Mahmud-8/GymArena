package com.gymarena.scoring;

import java.time.Duration;
import java.util.List;

/** Test fixtures: ranked 1v1 squat session SES-1001, target 20, +10 on completion, -3 on timeout. */
final class ScoringFixtures {

    static final String SESSION_ID = "SES-1001";
    static final String OMAR = "MBR-0042";
    static final String SARA = "MBR-0057";

    private ScoringFixtures() {
    }

    /** Omar reached 20 repetitions after 95 s. */
    static ParticipantResult omarReached() {
        return new ParticipantResult(OMAR, 20, 20, 10, 3, Duration.ofSeconds(95));
    }

    /** Sara stopped at 18 repetitions when the 120 s limit ended. */
    static ParticipantResult saraBelowTarget() {
        return new ParticipantResult(SARA, 18, 20, 10, 3, null);
    }

    static SessionOutcome outcome(OutcomeStatus status, boolean ranked, boolean timeLimitReached,
                                  WinnerRule rule, ParticipantResult... results) {
        return new SessionOutcome(SESSION_ID, status, ranked, timeLimitReached, rule, List.of(results));
    }

    /** Completed ranked 1v1 at the time limit: Omar 20/20, Sara 18/20, most repetitions wins. */
    static SessionOutcome completedRanked() {
        return outcome(OutcomeStatus.COMPLETED, true, true, WinnerRule.MOST_REPETITIONS,
                omarReached(), saraBelowTarget());
    }
}
