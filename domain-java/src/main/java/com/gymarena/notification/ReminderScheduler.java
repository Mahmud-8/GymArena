package com.gymarena.notification;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;

/** Control class for reminder scheduling (FR-07.2 to FR-07.4). */
public class ReminderScheduler {

    static final String CHANNEL = "WHATSAPP";

    private final IReminderStore store;
    private final List<Integer> offsetDays;

    public ReminderScheduler(IReminderStore store, List<Integer> offsetDays) {
        this.store = Objects.requireNonNull(store);
        if (offsetDays == null || offsetDays.isEmpty()) {
            throw new IllegalArgumentException("At least one reminder offset is required");
        }
        this.offsetDays = List.copyOf(offsetDays);
    }

    /** Message 1: one reminder per configured offset, skipping keys that already exist. */
    public List<ReminderJob> schedule(String memberId, LocalDate expiryDate) {
        List<ReminderJob> created = new ArrayList<>();
        for (int offset : offsetDays) {
            ReminderKey key = new ReminderKey(memberId, expiryDate, offset, CHANNEL);
            if (store.exists(key)) {                                           // 1.1
                continue;                                                      // FR-07.4
            }
            ReminderJob job = new ReminderJob(store.nextJobId(), key);         // 1.2, 1.3
            store.saveJob(job);                                                // 1.4
            created.add(job);
        }
        return created;
    }

    /** Message 2: renewal recorded, so old reminders are cancelled and new ones scheduled (FR-07.3). */
    public List<ReminderJob> onRenewal(String memberId, LocalDate previousExpiry, LocalDate revisedExpiry) {
        for (ReminderJob old : store.findPending(memberId, previousExpiry)) {   // 2.1
            old.cancel();                                                      // 2.2
            store.saveJob(old);                                                // 2.3
        }
        return schedule(memberId, revisedExpiry);                              // 2.4
    }
}
