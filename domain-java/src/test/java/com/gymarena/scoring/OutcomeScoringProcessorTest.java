package com.gymarena.scoring;

import static com.gymarena.scoring.ScoringFixtures.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InOrder;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** Scenario "Score a finalized session": mocks = session outcome client and scoring store. */
@ExtendWith(MockitoExtension.class)
class OutcomeScoringProcessorTest {

    @Mock ISessionOutcomeReader outcomes;   // :SessionOutcomeClient
    @Mock IScoringStore store;              // :SqlScoringStore

    OutcomeScoringProcessor processor;

    @BeforeEach
    void setUp() {
        processor = new OutcomeScoringProcessor(outcomes, store, new PointRule());
    }

    @Test
    @DisplayName("TC-SCR-01: completed ranked 1v1: 1.1 findReceipt, 1.2 findOutcome, 1.5 findEntry x2, 1.7 saveReceipt")
    void TC_SCR_01_completedRankedSession() {
        LeaderboardEntry omar = LeaderboardEntry.restore(OMAR, 40);
        LeaderboardEntry sara = LeaderboardEntry.restore(SARA, 25);
        when(store.findReceipt(SESSION_ID)).thenReturn(Optional.empty());
        when(outcomes.findOutcome(SESSION_ID)).thenReturn(Optional.of(completedRanked()));
        when(store.findEntry(OMAR)).thenReturn(Optional.of(omar));
        when(store.findEntry(SARA)).thenReturn(Optional.of(sara));

        ScoreReceipt receipt = processor.process(SESSION_ID);

        assertEquals(Map.of(OMAR, 10, SARA, -3), receipt.pointsByMember());
        assertEquals(Optional.of(OMAR), receipt.winnerId());
        assertFalse(receipt.tie());
        assertEquals(50, omar.getPoints());
        assertEquals(22, sara.getPoints());
        InOrder order = inOrder(store, outcomes);
        order.verify(store).findReceipt(SESSION_ID);
        order.verify(outcomes).findOutcome(SESSION_ID);
        order.verify(store).findEntry(OMAR);
        order.verify(store).findEntry(SARA);
        order.verify(store).saveReceipt(receipt, List.of(omar, sara));
        verifyNoMoreInteractions(store, outcomes);
    }

    @Test
    @DisplayName("TC-SCR-02: an already processed session is not scored again")
    void TC_SCR_02_processedOnlyOnce() {
        ScoreReceipt stored = new ScoreReceipt(SESSION_ID, Map.of(OMAR, 10, SARA, -3), Optional.of(OMAR), false);
        when(store.findReceipt(SESSION_ID)).thenReturn(Optional.of(stored));

        assertSame(stored, processor.process(SESSION_ID));
        verifyNoInteractions(outcomes);
        verify(store, never()).saveReceipt(any(), any());
    }

    @Test
    @DisplayName("TC-SCR-03: a session stopped for discomfort gives no points and no winner")
    void TC_SCR_03_stoppedNoPoints() {
        when(store.findReceipt(SESSION_ID)).thenReturn(Optional.empty());
        when(outcomes.findOutcome(SESSION_ID)).thenReturn(Optional.of(outcome(OutcomeStatus.STOPPED, true, false,
                WinnerRule.MOST_REPETITIONS, omarReached(), saraBelowTarget())));
        when(store.findEntry(any())).thenAnswer(inv -> Optional.of(LeaderboardEntry.restore(inv.getArgument(0), 30)));

        ScoreReceipt receipt = processor.process(SESSION_ID);

        assertEquals(Map.of(OMAR, 0, SARA, 0), receipt.pointsByMember());
        assertTrue(receipt.winnerId().isEmpty());
        assertFalse(receipt.tie());
    }

    @Test
    @DisplayName("TC-SCR-04: an incomplete session gives no points and no winner")
    void TC_SCR_04_incompleteNoPoints() {
        when(store.findReceipt(SESSION_ID)).thenReturn(Optional.empty());
        when(outcomes.findOutcome(SESSION_ID)).thenReturn(Optional.of(outcome(OutcomeStatus.INCOMPLETE, true, false,
                WinnerRule.MOST_REPETITIONS, omarReached(), saraBelowTarget())));
        when(store.findEntry(any())).thenAnswer(inv -> Optional.of(LeaderboardEntry.restore(inv.getArgument(0), 30)));

        ScoreReceipt receipt = processor.process(SESSION_ID);

        assertTrue(receipt.pointsByMember().values().stream().allMatch(p -> p == 0));
        assertTrue(receipt.winnerId().isEmpty());
    }

    @Test
    @DisplayName("TC-SCR-05: a practice session does not change the leaderboard")
    void TC_SCR_05_practiceExcluded() {
        when(store.findReceipt(SESSION_ID)).thenReturn(Optional.empty());
        when(outcomes.findOutcome(SESSION_ID)).thenReturn(Optional.of(outcome(OutcomeStatus.COMPLETED, false, true,
                WinnerRule.MOST_REPETITIONS, omarReached(), saraBelowTarget())));

        ScoreReceipt receipt = processor.process(SESSION_ID);

        assertEquals(10, receipt.pointsByMember().get(OMAR));
        verify(store, never()).findEntry(any());
        verify(store).saveReceipt(receipt, List.of());
    }

    @Test
    @DisplayName("TC-SCR-06: equal repetitions under MOST_REPETITIONS is a tie")
    void TC_SCR_06_tie() {
        ParticipantResult sara20 = new ParticipantResult(SARA, 20, 20, 10, 3, Duration.ofSeconds(110));
        when(store.findReceipt(SESSION_ID)).thenReturn(Optional.empty());
        when(outcomes.findOutcome(SESSION_ID)).thenReturn(Optional.of(outcome(OutcomeStatus.COMPLETED, true, false,
                WinnerRule.MOST_REPETITIONS, omarReached(), sara20)));
        when(store.findEntry(any())).thenAnswer(inv -> Optional.of(LeaderboardEntry.restore(inv.getArgument(0), 0)));

        ScoreReceipt receipt = processor.process(SESSION_ID);

        assertTrue(receipt.tie());
        assertTrue(receipt.winnerId().isEmpty());
    }

    @Test
    @DisplayName("TC-SCR-07: FIRST_TO_TARGET: the member who reached the target sooner wins")
    void TC_SCR_07_firstToTarget() {
        ParticipantResult saraFaster = new ParticipantResult(SARA, 20, 20, 10, 3, Duration.ofSeconds(80));
        when(store.findReceipt(SESSION_ID)).thenReturn(Optional.empty());
        when(outcomes.findOutcome(SESSION_ID)).thenReturn(Optional.of(outcome(OutcomeStatus.COMPLETED, true, false,
                WinnerRule.FIRST_TO_TARGET, omarReached(), saraFaster)));
        when(store.findEntry(any())).thenAnswer(inv -> Optional.of(LeaderboardEntry.restore(inv.getArgument(0), 0)));

        assertEquals(Optional.of(SARA), processor.process(SESSION_ID).winnerId());
    }

    @Test
    @DisplayName("TC-SCR-08: solo session: points only, no winner; a member without an entry starts from 0")
    void TC_SCR_08_soloSession() {
        when(store.findReceipt(SESSION_ID)).thenReturn(Optional.empty());
        when(outcomes.findOutcome(SESSION_ID)).thenReturn(Optional.of(outcome(OutcomeStatus.COMPLETED, true, false,
                WinnerRule.MOST_REPETITIONS, omarReached())));
        when(store.findEntry(OMAR)).thenReturn(Optional.empty());

        ScoreReceipt receipt = processor.process(SESSION_ID);

        assertTrue(receipt.winnerId().isEmpty());
        assertFalse(receipt.tie());
        verify(store).saveReceipt(eq(receipt), argThat(list -> list.size() == 1 && list.get(0).getPoints() == 10));
    }

    @Test
    @DisplayName("TC-SCR-09: a session without a finalized outcome is rejected and nothing is saved")
    void TC_SCR_09_unknownSession() {
        when(store.findReceipt("SES-404")).thenReturn(Optional.empty());
        when(outcomes.findOutcome("SES-404")).thenReturn(Optional.empty());

        assertThrows(IllegalArgumentException.class, () -> processor.process("SES-404"));
        verify(store, never()).saveReceipt(any(), any());
    }
}
