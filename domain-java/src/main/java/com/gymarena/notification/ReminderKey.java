package com.gymarena.notification;

import java.time.LocalDate;
import java.util.Objects;

/** Duplicate-suppression key of a reminder: member, expiry date, offset and channel (FR-07.4). */
public record ReminderKey(String memberId, LocalDate expiryDate, int offsetDays, String channel) {

    public ReminderKey {
        Objects.requireNonNull(memberId, "memberId");
        Objects.requireNonNull(expiryDate, "expiryDate");
        Objects.requireNonNull(channel, "channel");
    }
}
