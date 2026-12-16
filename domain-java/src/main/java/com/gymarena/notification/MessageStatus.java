package com.gymarena.notification;

/** Delivery states of a {@link MessageRecord} from provider acknowledgements (FR-08.2). */
public enum MessageStatus {
    PENDING,
    ACCEPTED,
    DELIVERED,
    FAILED
}
