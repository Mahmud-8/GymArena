package com.gymarena.notification;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

/** Persistence port realized by SqlNotificationStore (reminder_jobs, message_records). */
public interface IReminderStore {
    boolean exists(ReminderKey key);

    String nextJobId();

    void saveJob(ReminderJob job);

    List<ReminderJob> findPending(String memberId, LocalDate expiryDate);

    Optional<ReminderJob> findJob(String jobId);

    String nextMessageId();

    void saveMessage(MessageRecord message);

    Optional<MessageRecord> findMessage(String messageId);
}
