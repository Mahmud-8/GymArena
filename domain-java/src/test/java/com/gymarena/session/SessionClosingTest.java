package com.gymarena.session;

import static com.gymarena.session.SessionFixtures.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InOrder;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** US-12 / GYM-41 "Close interrupted or discomfort-stopped attempts": mocks = session store and tracking. */
@ExtendWith(MockitoExtension.class)
class SessionClosingTest {

    static final Instant RESTART_AT = Instant.parse("2026-11-22T10:01:00Z");   // 60 s after start

    @Mock ISessionStore store;          // :SqlSessionStore
    @Mock ITrackingControl tracking;    // :TrackingClient

    SessionLifecycle lifecycle(Instant now) {
        return new SessionLifecycle(store, tracking, new RecoveryPolicy(), clockAt(now));
    }

    @Test
    @DisplayName("TC-SES-35: AC-12.1 a discomfort stop records its reason in the outcome and is not a valid result")
    void TC_SES_35_discomfortOutcome() {
        ChallengeSession s1001 = activeSession();
        when(store.findById(SESSION_ID)).thenReturn(Optional.of(s1001));

        lifecycle(LOST_AT).reportDiscomfort(SESSION_ID);
        SessionRecord record = lifecycle(LOST_AT).outcome(SESSION_ID);

        assertEquals(SessionStatus.STOPPED, record.status());
        assertEquals(InterruptionReason.DISCOMFORT, record.interruptionReason());
        assertFalse(record.valid());
        assertEquals(Duration.ofSeconds(95), record.activeTime());
    }

    @Test
    @DisplayName("TC-SES-36: AC-12.2 closeUnresolved: 1.1 findById, stop counting, save; INCOMPLETE without a valid result")
    void TC_SES_36_closeUnresolved() {
        ChallengeSession s1001 = pausedSession();
        when(store.findById(SESSION_ID)).thenReturn(Optional.of(s1001));

        assertEquals(SessionStatus.INCOMPLETE, lifecycle(RESUMED_AT).closeUnresolved(SESSION_ID));

        InOrder order = inOrder(store, tracking);
        order.verify(store).findById(SESSION_ID);
        order.verify(tracking).pauseCounting(SESSION_ID);
        order.verify(store).save(s1001);
        SessionRecord record = s1001.record();
        assertFalse(record.valid());
        assertEquals(InterruptionReason.TRACKING_LOST, record.interruptionReason());
    }

    @Test
    @DisplayName("TC-SES-37: AC-12.3 a restart makes live attempts INCOMPLETE with members, counts, active time and reason")
    void TC_SES_37_restartRecovery() {
        ChallengeSession active = activeSession();
        ChallengeSession paused = new ChallengeSession("SES-1002", SessionMode.SOLO, squatRules(),
                List.of(new SessionParticipant(SARA, "LEFT")));
        paused.start(true, STARTED_AT);
        paused.pause(InterruptionReason.TRACKING_LOST, "LEFT", Instant.parse("2026-11-22T10:00:40Z"));
        when(store.findById(SESSION_ID)).thenReturn(Optional.of(active));
        when(store.findById("SES-1002")).thenReturn(Optional.of(paused));

        List<SessionRecord> records = lifecycle(RESTART_AT).recoverAfterRestart(List.of(SESSION_ID, "SES-1002"));

        SessionRecord first = records.get(0);
        assertEquals(SessionStatus.INCOMPLETE, first.status());
        assertEquals(List.of(new SessionRecord.Count(OMAR, 14), new SessionRecord.Count(SARA, 12)), first.counts());
        assertEquals(Duration.ofSeconds(60), first.activeTime());
        assertEquals(InterruptionReason.APPLICATION_RESTART, first.interruptionReason());
        assertFalse(first.valid());
        assertEquals(Duration.ofSeconds(40), records.get(1).activeTime());     // paused time is not counted
        verify(store).save(active);
        verify(store).save(paused);
        verifyNoInteractions(tracking);
    }

    @Test
    @DisplayName("TC-SES-38: AC-12.3 a completed attempt is the only valid outcome; a live one has no outcome yet")
    void TC_SES_38_validityAndLiveOutcome() {
        ChallengeSession s = activeSession();
        assertThrows(IllegalStateException.class, s::record);
        s.complete(Instant.parse("2026-11-22T10:02:00Z"));                     // time limit reached
        SessionRecord record = s.record();
        assertTrue(record.valid());
        assertNull(record.interruptionReason());
        assertThrows(IllegalStateException.class, () -> s.interruptByRestart(RESTART_AT));
        assertThrows(IllegalStateException.class, () -> createdSession().interruptByRestart(RESTART_AT));
    }

    @Test
    @DisplayName("TC-SES-39: AC-03.2 an uncertain position swap pauses the attempt with POSITION_SWAP_UNCERTAIN")
    void TC_SES_39_positionSwapPauses() {
        ChallengeSession s1001 = activeSession();
        when(store.findById(SESSION_ID)).thenReturn(Optional.of(s1001));

        assertEquals(SessionStatus.PAUSED, lifecycle(LOST_AT).onAttributionUncertain(SESSION_ID, "RIGHT"));
        assertEquals(SessionStatus.PAUSED, lifecycle(LOST_AT).onAttributionUncertain(SESSION_ID, "RIGHT"));

        assertEquals(1, s1001.getInterruptions().size());
        assertEquals(InterruptionReason.POSITION_SWAP_UNCERTAIN, s1001.getInterruptions().get(0).reason());
        verify(tracking, times(1)).pauseCounting(SESSION_ID);
        verify(store, times(1)).save(s1001);
    }
}
