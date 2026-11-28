package com.gymarena.notification;

import static com.gymarena.notification.NotificationFixtures.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InOrder;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** Scenario "Schedule renewal reminders": mock = the reminder store. */
@ExtendWith(MockitoExtension.class)
class ReminderSchedulerTest {

    @Mock IReminderStore store;   // :SqlNotificationStore

    ReminderScheduler scheduler;

    @BeforeEach
    void setUp() {
        scheduler = new ReminderScheduler(store, OFFSETS);
    }

    @Test
    @DisplayName("TC-NOT-01: schedule creates one reminder per offset (1.1 exists, 1.2 nextJobId, 1.4 saveJob)")
    void TC_NOT_01_scheduleOnePerOffset() {
        when(store.exists(any())).thenReturn(false);
        when(store.nextJobId()).thenReturn("RJ-501", "RJ-502");

        List<ReminderJob> jobs = scheduler.schedule(MEMBER_ID, EXPIRY);

        assertEquals(2, jobs.size());
        assertEquals(LocalDate.of(2026, 11, 23), jobs.get(0).getDueDate());
        assertEquals(LocalDate.of(2026, 11, 29), jobs.get(1).getDueDate());
        assertTrue(jobs.stream().allMatch(j -> j.getStatus() == JobStatus.PENDING));
        InOrder order = inOrder(store);
        order.verify(store).exists(key(EXPIRY, 7));
        order.verify(store).nextJobId();
        order.verify(store).saveJob(jobs.get(0));
        order.verify(store).exists(key(EXPIRY, 1));
        order.verify(store).nextJobId();
        order.verify(store).saveJob(jobs.get(1));
        verifyNoMoreInteractions(store);
    }

    @Test
    @DisplayName("TC-NOT-02: a reminder with the same member, expiry, offset and channel is not created twice")
    void TC_NOT_02_duplicateSuppressed() {
        when(store.exists(key(EXPIRY, 7))).thenReturn(true);
        when(store.exists(key(EXPIRY, 1))).thenReturn(false);
        when(store.nextJobId()).thenReturn("RJ-502");

        List<ReminderJob> jobs = scheduler.schedule(MEMBER_ID, EXPIRY);

        assertEquals(1, jobs.size());
        assertEquals(1, jobs.get(0).getKey().offsetDays());
        verify(store, times(1)).nextJobId();
        verify(store, times(1)).saveJob(any());
    }

    @Test
    @DisplayName("TC-NOT-03: a renewal cancels the old pending reminders and schedules new ones (2.1-2.4)")
    void TC_NOT_03_renewalCancelsAndReschedules() {
        ReminderJob old7 = pendingJob();
        ReminderJob old1 = new ReminderJob("RJ-502", key(EXPIRY, 1));
        when(store.findPending(MEMBER_ID, EXPIRY)).thenReturn(List.of(old7, old1));
        when(store.exists(any())).thenReturn(false);
        when(store.nextJobId()).thenReturn("RJ-601", "RJ-602");

        List<ReminderJob> created = scheduler.onRenewal(MEMBER_ID, EXPIRY, REVISED_EXPIRY);

        assertEquals(JobStatus.CANCELLED, old7.getStatus());
        assertEquals(JobStatus.CANCELLED, old1.getStatus());
        assertEquals(List.of(LocalDate.of(2027, 2, 21), LocalDate.of(2027, 2, 27)),
                created.stream().map(ReminderJob::getDueDate).toList());
        InOrder order = inOrder(store);
        order.verify(store).findPending(MEMBER_ID, EXPIRY);
        order.verify(store).saveJob(old7);
        order.verify(store).saveJob(old1);
        order.verify(store).exists(key(REVISED_EXPIRY, 7));
    }

    @Test
    @DisplayName("TC-NOT-04: the scheduler needs at least one configured offset")
    void TC_NOT_04_offsetsRequired() {
        assertThrows(IllegalArgumentException.class, () -> new ReminderScheduler(store, List.of()));
        assertThrows(IllegalArgumentException.class, () -> new ReminderScheduler(store, null));
        assertThrows(NullPointerException.class, () -> new ReminderScheduler(null, OFFSETS));
    }
}
