package com.gymarena.notification;

import static com.gymarena.notification.NotificationFixtures.*;
import static org.junit.jupiter.api.Assertions.*;

import java.time.LocalDate;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

/** Transitions of the ReminderJob and MessageRecord state diagrams, valid and invalid. */
class NotificationStateTest {

    @Nested
    @DisplayName("Valid transitions")
    class Valid {

        @ParameterizedTest(name = "offset {0} days -> due {1}")
        @CsvSource({"7, 2026-11-23", "1, 2026-11-29", "0, 2026-11-30", "-3, 2026-12-03"})
        @DisplayName("TC-NOT-14: [*] -> PENDING; due date = expiry - offset (parameterized, 4 runs)")
        void TC_NOT_14_pendingWithDueDate(int offset, LocalDate due) {
            ReminderJob job = new ReminderJob("RJ-1", key(EXPIRY, offset));
            assertEquals(JobStatus.PENDING, job.getStatus());
            assertEquals(due, job.getDueDate());
            assertEquals("RJ-1", job.getJobId());
        }

        @Test
        @DisplayName("TC-NOT-15: ReminderJob PENDING -> RELEASED and PENDING -> CANCELLED")
        void TC_NOT_15_releaseAndCancel() {
            ReminderJob a = pendingJob();
            a.release();
            assertEquals(JobStatus.RELEASED, a.getStatus());
            ReminderJob b = pendingJob();
            b.cancel();
            assertEquals(JobStatus.CANCELLED, b.getStatus());
        }

        @Test
        @DisplayName("TC-NOT-16: MessageRecord PENDING -> ACCEPTED -> DELIVERED")
        void TC_NOT_16_acceptedThenDelivered() {
            MessageRecord m = pendingMessage();
            assertEquals(MessageStatus.PENDING, m.getStatus());
            m.accepted("wamid-1");
            assertEquals(MessageStatus.ACCEPTED, m.getStatus());
            m.delivered();
            assertEquals(MessageStatus.DELIVERED, m.getStatus());
            assertEquals("MSG-9001", m.getMessageId());
            assertEquals(1, m.getAttempts());
        }

        @Test
        @DisplayName("TC-NOT-17: MessageRecord PENDING -> FAILED and FAILED -> PENDING on retry [not confirmed sent]")
        void TC_NOT_17_failAndRetry() {
            MessageRecord m = pendingMessage();
            m.failed();
            assertEquals(MessageStatus.FAILED, m.getStatus());
            assertEquals(1, m.getAttempts());
            m.retry(false);
            assertEquals(MessageStatus.PENDING, m.getStatus());
        }
    }

    @Nested
    @DisplayName("Invalid transitions")
    class Invalid {

        @Test
        @DisplayName("TC-NOT-18: ReminderJob: release a CANCELLED job, cancel a RELEASED job, release twice")
        void TC_NOT_18_jobInvalidTransitions() {
            ReminderJob cancelled = pendingJob();
            cancelled.cancel();
            assertThrows(IllegalStateException.class, cancelled::release);
            ReminderJob released = pendingJob();
            released.release();
            assertThrows(IllegalStateException.class, released::cancel);
            assertThrows(IllegalStateException.class, released::release);
        }

        @Test
        @DisplayName("TC-NOT-19: MessageRecord: deliver a PENDING message, accept twice, fail a DELIVERED message")
        void TC_NOT_19_messageInvalidTransitions() {
            assertThrows(IllegalStateException.class, () -> pendingMessage().delivered());
            assertThrows(IllegalStateException.class, () -> acceptedMessage().accepted("wamid-9"));
            MessageRecord delivered = acceptedMessage();
            delivered.delivered();
            assertThrows(IllegalStateException.class, delivered::failed);
        }

        @Test
        @DisplayName("TC-NOT-20: MessageRecord: retry an ACCEPTED message or one confirmed as sent")
        void TC_NOT_20_retryInvalid() {
            assertThrows(IllegalStateException.class, () -> acceptedMessage().retry(false));
            MessageRecord failed = failedMessage();
            assertThrows(IllegalStateException.class, () -> failed.retry(true));
            assertEquals(MessageStatus.FAILED, failed.getStatus());
        }

        @Test
        @DisplayName("TC-NOT-21: blank message text and reminder key without member are rejected")
        void TC_NOT_21_invalidValues() {
            assertThrows(IllegalArgumentException.class, () -> new MessageRecord("MSG-1", MEMBER_ID, " "));
            assertThrows(IllegalArgumentException.class, () -> new MessageRecord("MSG-1", MEMBER_ID, null));
            assertThrows(NullPointerException.class, () -> new ReminderKey(null, EXPIRY, 7, "WHATSAPP"));
        }
    }
}
