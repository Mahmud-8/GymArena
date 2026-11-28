package com.gymarena.notification;

import java.util.Objects;

/**
 * One logical WhatsApp message kept in the member's history (FR-08.2, FR-08.6). State diagram:
 * PENDING -accepted-> ACCEPTED -delivered-> DELIVERED; PENDING or ACCEPTED -failed-> FAILED;
 * FAILED -retry [not confirmed sent]-> PENDING.
 */
public class MessageRecord {

    private final String messageId;
    private final String memberId;
    private final String text;
    private MessageStatus status = MessageStatus.PENDING;
    private String providerMessageId;
    private int attempts;

    public MessageRecord(String messageId, String memberId, String text) {
        this.messageId = Objects.requireNonNull(messageId, "messageId");
        this.memberId = Objects.requireNonNull(memberId, "memberId");
        if (text == null || text.isBlank()) {
            throw new IllegalArgumentException("Message text is required");
        }
        this.text = text;
    }

    /** PENDING --provider accepted / store provider id--> ACCEPTED. */
    public void accepted(String providerId) {
        if (status != MessageStatus.PENDING) {
            throw new IllegalStateException("Only a pending message can be accepted, not " + status);
        }
        this.providerMessageId = Objects.requireNonNull(providerId, "providerId");
        attempts++;
        status = MessageStatus.ACCEPTED;
    }

    /** ACCEPTED --delivery acknowledgement--> DELIVERED. */
    public void delivered() {
        if (status != MessageStatus.ACCEPTED) {
            throw new IllegalStateException("Only an accepted message can be delivered, not " + status);
        }
        status = MessageStatus.DELIVERED;
    }

    /** PENDING or ACCEPTED --failure--> FAILED. */
    public void failed() {
        if (status != MessageStatus.PENDING && status != MessageStatus.ACCEPTED) {
            throw new IllegalStateException("Cannot fail a message in state " + status);
        }
        if (status == MessageStatus.PENDING) {
            attempts++;
        }
        status = MessageStatus.FAILED;
    }

    /** FAILED --retry [provider has not confirmed it as sent]--> PENDING (FR-08.3). */
    public void retry(boolean confirmedSent) {
        if (status != MessageStatus.FAILED) {
            throw new IllegalStateException("Only a failed message can be retried, not " + status);
        }
        if (confirmedSent) {
            throw new IllegalStateException("The provider already confirmed this message as sent");
        }
        status = MessageStatus.PENDING;
    }

    public String getMessageId() { return messageId; }
    public String getMemberId() { return memberId; }
    public String getText() { return text; }
    public MessageStatus getStatus() { return status; }
    public String getProviderMessageId() { return providerMessageId; }
    public int getAttempts() { return attempts; }
}
