package com.gymarena.notification;

import java.time.LocalDate;
import java.util.Objects;

/**
 * A scheduled renewal reminder (FR-07.2). State diagram: PENDING -release-> RELEASED,
 * PENDING -cancel-> CANCELLED.
 */
public class ReminderJob {

    private final String jobId;
    private final ReminderKey key;
    private final LocalDate dueDate;
    private JobStatus status = JobStatus.PENDING;

    public ReminderJob(String jobId, ReminderKey key) {
        this.jobId = Objects.requireNonNull(jobId, "jobId");
        this.key = Objects.requireNonNull(key, "key");
        this.dueDate = key.expiryDate().minusDays(key.offsetDays());
    }

    /** PENDING --release [current expiry still matches]--> RELEASED (FR-07.5). */
    public void release() {
        requirePending("release");
        status = JobStatus.RELEASED;
    }

    /** PENDING --cancel [renewed or expiry changed]--> CANCELLED (FR-07.3, FR-07.5). */
    public void cancel() {
        requirePending("cancel");
        status = JobStatus.CANCELLED;
    }

    private void requirePending(String operation) {
        if (status != JobStatus.PENDING) {
            throw new IllegalStateException("Cannot " + operation + " a reminder in state " + status);
        }
    }

    public String getJobId() { return jobId; }
    public ReminderKey getKey() { return key; }
    public LocalDate getDueDate() { return dueDate; }
    public JobStatus getStatus() { return status; }
}
