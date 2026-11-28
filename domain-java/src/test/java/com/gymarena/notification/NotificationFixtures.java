package com.gymarena.notification;

import java.time.LocalDate;
import java.util.List;

/** Test fixtures: reminders for member MBR-0042 whose subscription expires on 2026-11-30. */
final class NotificationFixtures {

    static final String MEMBER_ID = "MBR-0042";
    static final String PHONE = "+201000000042";
    static final LocalDate EXPIRY = LocalDate.of(2026, 11, 30);
    static final LocalDate REVISED_EXPIRY = LocalDate.of(2027, 2, 28);
    static final List<Integer> OFFSETS = List.of(7, 1);           // 7 days and 1 day before expiry
    static final String TEXT = "Your GymArena membership expires on 2026-11-30.";

    private NotificationFixtures() {
    }

    static ReminderKey key(LocalDate expiry, int offset) {
        return new ReminderKey(MEMBER_ID, expiry, offset, "WHATSAPP");
    }

    /** rj501 : ReminderJob {7 days before 2026-11-30, due 2026-11-23, PENDING}. */
    static ReminderJob pendingJob() {
        return new ReminderJob("RJ-501", key(EXPIRY, 7));
    }

    static MessageRecord pendingMessage() {
        return new MessageRecord("MSG-9001", MEMBER_ID, TEXT);
    }

    static MessageRecord acceptedMessage() {
        MessageRecord m = pendingMessage();
        m.accepted("wamid-1");
        return m;
    }

    static MessageRecord failedMessage() {
        MessageRecord m = acceptedMessage();
        m.failed();
        return m;
    }
}
