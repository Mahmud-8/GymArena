package com.gymarena.scoring;

/** Configured point rule (ConfiguredPointRule in PM1): points change for one participant. */
public class PointRule {

    /** FR-15.1 to FR-15.3. */
    public int pointsFor(SessionOutcome outcome, ParticipantResult result) {
        if (outcome.status() != OutcomeStatus.COMPLETED) {
            return 0;                                                          // FR-15.3
        }
        if (result.reachedTarget()) {
            return result.completionPoints();                                  // FR-15.1
        }
        if (outcome.timeLimitReached()) {
            return -result.timeoutDeduction();                                 // FR-15.2
        }
        return 0;
    }
}
