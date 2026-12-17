package com.gymarena.scoring;

import static com.gymarena.scoring.ScoringFixtures.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

import java.time.Duration;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;

/** Point rule, winner rule, leaderboard manager and invalid scoring inputs. */
class ScoringRulesTest {

    private final PointRule rule = new PointRule();

    @Nested
    @DisplayName("Point and winner rules")
    class Rules {

        @Test
        @DisplayName("TC-SCR-10: reaching the target gives +completion points")
        void TC_SCR_10_completionPoints() {
            assertEquals(10, rule.pointsFor(completedRanked(), omarReached()));
        }

        @Test
        @DisplayName("TC-SCR-11: time limit reached below the target gives -timeout points")
        void TC_SCR_11_timeoutDeduction() {
            assertEquals(-3, rule.pointsFor(completedRanked(), saraBelowTarget()));
        }

        @Test
        @DisplayName("TC-SCR-12: below the target without reaching the time limit gives 0")
        void TC_SCR_12_noTimeoutNoDeduction() {
            SessionOutcome noTimeout = outcome(OutcomeStatus.COMPLETED, true, false, WinnerRule.MOST_REPETITIONS,
                    omarReached(), saraBelowTarget());
            assertEquals(0, rule.pointsFor(noTimeout, saraBelowTarget()));
        }

        @Test
        @DisplayName("TC-SCR-13: FIRST_TO_TARGET when one or neither member reached the target")
        void TC_SCR_13_firstToTargetEdgeCases() {
            ParticipantResult saraNever = saraBelowTarget();
            ParticipantResult omarNever = new ParticipantResult(OMAR, 15, 20, 10, 3, null);
            assertTrue(OutcomeScoringProcessor.compare(WinnerRule.FIRST_TO_TARGET, omarReached(), saraNever) > 0);
            assertTrue(OutcomeScoringProcessor.compare(WinnerRule.FIRST_TO_TARGET, saraNever, omarReached()) < 0);
            assertEquals(0, OutcomeScoringProcessor.compare(WinnerRule.FIRST_TO_TARGET, omarNever, saraNever));
            ParticipantResult saraSame = new ParticipantResult(SARA, 20, 20, 10, 3, Duration.ofSeconds(95));
            assertEquals(0, OutcomeScoringProcessor.compare(WinnerRule.FIRST_TO_TARGET, omarReached(), saraSame));
        }
    }

    @Nested
    @DisplayName("Leaderboard")
    class Leaderboard {

        @Test
        @DisplayName("TC-SCR-14: a newly registered member gets one entry with 0 points")
        void TC_SCR_14_newMemberZeroPoints() {
            IScoringStore store = mock(IScoringStore.class);
            when(store.findEntry(OMAR)).thenReturn(Optional.empty());

            LeaderboardEntry entry = new LeaderboardManager(store).onMemberRegistered(OMAR);

            assertEquals(0, entry.getPoints());
            assertEquals(OMAR, entry.getMemberId());
            verify(store).saveEntry(entry);
        }

        @Test
        @DisplayName("TC-SCR-15: registering the same member again does not create a second entry")
        void TC_SCR_15_noDuplicateEntry() {
            IScoringStore store = mock(IScoringStore.class);
            LeaderboardEntry existing = LeaderboardEntry.restore(OMAR, 40);
            when(store.findEntry(OMAR)).thenReturn(Optional.of(existing));

            assertSame(existing, new LeaderboardManager(store).onMemberRegistered(OMAR));
            verify(store, never()).saveEntry(any());
        }

        @Test
        @DisplayName("TC-SCR-16: standings are ordered by points, highest first, ties by member id")
        void TC_SCR_16_standingsOrder() {
            IScoringStore store = mock(IScoringStore.class);
            when(store.findAllEntries()).thenReturn(List.of(LeaderboardEntry.restore("MBR-0010", 22),
                    LeaderboardEntry.restore(SARA, 50), LeaderboardEntry.restore(OMAR, 50)));

            List<String> order = new LeaderboardManager(store).standings().stream()
                    .map(LeaderboardEntry::getMemberId).toList();

            assertEquals(List.of(OMAR, SARA, "MBR-0010"), order);
        }
    }

    @Nested
    @DisplayName("Invalid inputs")
    class Invalid {

        @Test
        @DisplayName("TC-SCR-17: an outcome needs one or two participants")
        void TC_SCR_17_participantCount() {
            assertThrows(IllegalArgumentException.class, () -> new SessionOutcome(SESSION_ID, OutcomeStatus.COMPLETED,
                    true, false, WinnerRule.MOST_REPETITIONS, List.of()));
            assertThrows(IllegalArgumentException.class, () -> new SessionOutcome(SESSION_ID, OutcomeStatus.COMPLETED,
                    true, false, WinnerRule.MOST_REPETITIONS,
                    List.of(omarReached(), saraBelowTarget(), omarReached())));
            assertThrows(IllegalArgumentException.class, () -> new SessionOutcome(SESSION_ID, OutcomeStatus.COMPLETED,
                    true, false, WinnerRule.MOST_REPETITIONS, null));
        }

        @Test
        @DisplayName("TC-SCR-18: negative repetitions, zero target or negative points are rejected")
        void TC_SCR_18_invalidResult() {
            assertThrows(IllegalArgumentException.class, () -> new ParticipantResult(OMAR, -1, 20, 10, 3, null));
            assertThrows(IllegalArgumentException.class, () -> new ParticipantResult(OMAR, 5, 0, 10, 3, null));
            assertThrows(IllegalArgumentException.class, () -> new ParticipantResult(OMAR, 5, 20, -1, 3, null));
            assertThrows(IllegalArgumentException.class, () -> new ParticipantResult(OMAR, 5, 20, 10, -1, null));
            assertThrows(NullPointerException.class,
                    () -> new OutcomeScoringProcessor(null, mock(IScoringStore.class), rule));
        }
    }
}
