package com.gymarena.scoring;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;

/** Control class for "Score a finalized session" (FR-15.1 to FR-15.5, FR-16.3). */
public class OutcomeScoringProcessor {

    private final ISessionOutcomeReader outcomes;
    private final IScoringStore store;
    private final PointRule pointRule;

    public OutcomeScoringProcessor(ISessionOutcomeReader outcomes, IScoringStore store, PointRule pointRule) {
        this.outcomes = Objects.requireNonNull(outcomes);
        this.store = Objects.requireNonNull(store);
        this.pointRule = Objects.requireNonNull(pointRule);
    }

    /** Message 1. */
    public ScoreReceipt process(String sessionId) {
        Optional<ScoreReceipt> existing = store.findReceipt(sessionId);        // 1.1
        if (existing.isPresent()) {
            return existing.get();                                             // FR-15.4
        }
        SessionOutcome outcome = outcomes.findOutcome(sessionId)               // 1.2
                .orElseThrow(() -> new IllegalArgumentException("No finalized outcome for " + sessionId));
        Map<String, Integer> points = new LinkedHashMap<>();
        for (ParticipantResult result : outcome.participants()) {
            points.put(result.memberId(), pointRule.pointsFor(outcome, result)); // 1.3
        }
        Optional<String> winner = Optional.empty();
        boolean tie = false;
        if (outcome.isOneVsOne() && outcome.status() == OutcomeStatus.COMPLETED) {
            ParticipantResult a = outcome.participants().get(0);
            ParticipantResult b = outcome.participants().get(1);
            int cmp = compare(outcome.winnerRule(), a, b);                     // 1.4
            tie = cmp == 0;
            winner = cmp > 0 ? Optional.of(a.memberId()) : cmp < 0 ? Optional.of(b.memberId()) : Optional.empty();
        }
        ScoreReceipt receipt = new ScoreReceipt(sessionId, points, winner, tie);
        List<LeaderboardEntry> changed = new ArrayList<>();
        if (outcome.ranked()) {                                                // FR-16.3
            for (Map.Entry<String, Integer> e : points.entrySet()) {
                LeaderboardEntry entry = store.findEntry(e.getKey())           // 1.5
                        .orElseGet(() -> LeaderboardEntry.initial(e.getKey()));
                entry.apply(e.getValue());                                     // 1.6
                changed.add(entry);
            }
        }
        store.saveReceipt(receipt, changed);                                   // 1.7
        return receipt;
    }

    /** Positive when a wins, negative when b wins, zero for a tie (FR-15.5). */
    static int compare(WinnerRule rule, ParticipantResult a, ParticipantResult b) {
        if (rule == WinnerRule.MOST_REPETITIONS) {
            return Integer.compare(a.repetitions(), b.repetitions());
        }
        if (a.targetReachedAfter() == null || b.targetReachedAfter() == null) {
            // Reaching the target beats not reaching it; neither reaching it is a tie.
            return Boolean.compare(a.targetReachedAfter() != null, b.targetReachedAfter() != null);
        }
        return b.targetReachedAfter().compareTo(a.targetReachedAfter());
    }
}
