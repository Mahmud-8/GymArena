package com.gymarena.tracking;

import static com.gymarena.tracking.TrackingFixtures.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.InOrder;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** Scenario "Count full repetitions and report tracking loss": mocks = the session notifier and the repetition feed. */
@ExtendWith(MockitoExtension.class)
class ExerciseTrackerTest {

    @Mock ISessionNotifier sessionNotifier;   // :SessionControlClient
    @Mock IRepetitionSink repetitionSink;     // :RepetitionFeed

    ExerciseTracker tracker;

    @BeforeEach
    void setUp() {
        tracker = new ExerciseTracker(SESSION_ID, new SquatCycle(), omarCounter(), monitor(),
                sessionNotifier, repetitionSink);
    }

    @Test
    @DisplayName("TC-EXT-01: a full squat (stand, bottom, stand) emits one repetition event")
    void TC_EXT_01_fullSquatEmitsOneRepetition() {
        tracker.resumeCounting();

        tracker.onFrame(standing(1));
        tracker.onFrame(bottom(2));
        tracker.onFrame(standing(3));

        assertEquals(1, tracker.getAcceptedRepetitions());
        verify(repetitionSink).repetitionAccepted(new RepetitionEvent(SESSION_ID, OMAR, LEFT, 1, at(3)));
        verifyNoMoreInteractions(repetitionSink);
        verifyNoInteractions(sessionNotifier);
    }

    @Test
    @DisplayName("TC-EXT-02: a half squat that never reaches the bottom is not counted")
    void TC_EXT_02_halfSquatNotCounted() {
        tracker.resumeCounting();

        tracker.onFrame(standing(1));
        tracker.onFrame(half(2));
        tracker.onFrame(standing(3));

        assertEquals(0, tracker.getAcceptedRepetitions());
        verifyNoInteractions(repetitionSink);
    }

    @Test
    @DisplayName("TC-EXT-03: no repetition events while the session is not active")
    void TC_EXT_03_noEventsWhileNotActive() {
        tracker.onFrame(standing(1));
        tracker.onFrame(bottom(2));
        tracker.onFrame(standing(3));

        assertFalse(tracker.isActive());
        assertEquals(0, tracker.getAcceptedRepetitions());
        verifyNoInteractions(repetitionSink);
    }

    @Test
    @DisplayName("TC-EXT-04: pauseCounting discards the unfinished cycle")
    void TC_EXT_04_pauseDiscardsPartialCycle() {
        tracker.resumeCounting();
        tracker.onFrame(standing(1));
        tracker.onFrame(bottom(2));

        tracker.pauseCounting();
        tracker.resumeCounting();
        tracker.onFrame(standing(10));               // would have completed the old cycle

        assertEquals(0, tracker.getAcceptedRepetitions());
        tracker.onFrame(bottom(11));
        tracker.onFrame(standing(12));
        assertEquals(1, tracker.getAcceptedRepetitions());
        verify(repetitionSink, times(1)).repetitionAccepted(any());
    }

    @Test
    @DisplayName("TC-EXT-05: losing visibility notifies Session Management once (1.1 isReliable, 1.3 trackingLost)")
    void TC_EXT_05_trackingLostNotifiesOnce() {
        tracker.resumeCounting();

        tracker.onFrame(hidden(1));
        tracker.onFrame(hidden(2));

        assertFalse(tracker.isReliable());
        verify(sessionNotifier, times(1)).trackingLost(SESSION_ID, LEFT);
        verifyNoMoreInteractions(sessionNotifier);
        verifyNoInteractions(repetitionSink);
    }

    @Test
    @DisplayName("TC-EXT-06: losing tracking in the middle of a squat drops that cycle")
    void TC_EXT_06_trackingLossDropsPartialCycle() {
        tracker.resumeCounting();
        tracker.onFrame(standing(1));
        tracker.onFrame(bottom(2));

        tracker.onFrame(hidden(3));
        tracker.onFrame(standing(4));

        assertEquals(0, tracker.getAcceptedRepetitions());
        verifyNoInteractions(repetitionSink);
    }

    @Test
    @DisplayName("TC-EXT-07: visibility back above the threshold sends trackingRestored after trackingLost")
    void TC_EXT_07_trackingRestoredAfterLost() {
        tracker.onFrame(hidden(1));
        tracker.onFrame(standing(2));

        assertTrue(tracker.isReliable());
        InOrder order = inOrder(sessionNotifier);
        order.verify(sessionNotifier).trackingLost(SESSION_ID, LEFT);
        order.verify(sessionNotifier).trackingRestored(SESSION_ID, LEFT);
        verifyNoMoreInteractions(sessionNotifier);
    }

    @Test
    @DisplayName("TC-EXT-08: each event carries the session, the confirmed member and the running count")
    void TC_EXT_08_eventsCarrySessionMemberAndCount() {
        tracker.resumeCounting();
        tracker.onFrame(standing(1));
        tracker.onFrame(bottom(2));
        tracker.onFrame(standing(3));
        tracker.onFrame(bottom(4));
        tracker.onFrame(standing(5));

        ArgumentCaptor<RepetitionEvent> events = ArgumentCaptor.forClass(RepetitionEvent.class);
        verify(repetitionSink, times(2)).repetitionAccepted(events.capture());
        List<RepetitionEvent> sent = events.getAllValues();
        assertEquals(List.of(1, 2), sent.stream().map(RepetitionEvent::count).toList());
        assertTrue(sent.stream().allMatch(e -> e.sessionId().equals(SESSION_ID) && e.memberId().equals(OMAR)));
        assertEquals(at(5), sent.get(1).acceptedAt());
    }

    @Test
    @DisplayName("TC-EXT-09: a full jumping jack (closed, open, closed) is counted")
    void TC_EXT_09_jumpingJackCounted() {
        ExerciseTracker jacks = new ExerciseTracker(SESSION_ID, new JumpingJackCycle(), omarCounter(), monitor(),
                sessionNotifier, repetitionSink);
        jacks.resumeCounting();

        jacks.onFrame(jackClosed(1));
        jacks.onFrame(jackOpen(2));
        jacks.onFrame(jackClosed(3));

        assertEquals(1, jacks.getAcceptedRepetitions());
        verify(repetitionSink).repetitionAccepted(new RepetitionEvent(SESSION_ID, OMAR, LEFT, 1, at(3)));
    }

    @Test
    @DisplayName("TC-EXT-10: ExerciseTracker needs a session id and all collaborators")
    void TC_EXT_10_constructorRejectsMissingCollaborators() {
        assertThrows(NullPointerException.class, () -> new ExerciseTracker(null, new SquatCycle(), omarCounter(),
                monitor(), sessionNotifier, repetitionSink));
        assertThrows(NullPointerException.class, () -> new ExerciseTracker(SESSION_ID, new SquatCycle(),
                omarCounter(), monitor(), null, repetitionSink));
    }

    @Test
    @DisplayName("TC-EXT-22: AC-03.1 a hidden pose sends one reliability-loss event naming the session and the position")
    void TC_EXT_22_reliabilityLossNamesSessionAndPosition() {
        tracker.resumeCounting();
        tracker.onFrame(standing(0));

        tracker.onFrame(hidden(1));

        verify(sessionNotifier).trackingLost(SESSION_ID, LEFT);
        assertFalse(tracker.isReliable());
    }

    @Test
    @DisplayName("TC-EXT-23: AC-03.2 an uncertain position swap is reported once and no repetition is attributed")
    void TC_EXT_23_positionSwapIsUnreliable() {
        tracker.resumeCounting();
        tracker.onFrame(standing(0));
        tracker.onFrame(bottom(1));                       // half-way through a squat

        tracker.onPositionsExchanged();
        tracker.onPositionsExchanged();
        tracker.onFrame(standing(2));                     // would complete the squat for a guessed member

        assertFalse(tracker.isReliable());
        assertEquals(0, tracker.getAcceptedRepetitions());
        verify(sessionNotifier, times(1)).attributionUncertain(SESSION_ID, LEFT);
        verifyNoInteractions(repetitionSink);
    }

    @Test
    @DisplayName("TC-EXT-24: AC-03.2 after the assignments are confirmed again, full repetitions count")
    void TC_EXT_24_countingResumesAfterConfirmation() {
        tracker.resumeCounting();
        tracker.onPositionsExchanged();

        tracker.confirmAttribution();
        tracker.onFrame(standing(3));
        tracker.onFrame(bottom(4));
        tracker.onFrame(standing(5));

        assertTrue(tracker.isReliable());
        assertEquals(1, tracker.getAcceptedRepetitions());
        verify(repetitionSink, times(1)).repetitionAccepted(any());
    }
}
