package com.gymarena.notification;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.Objects;
import java.util.Optional;

/** Control class for releasing and delivering reminders (FR-07.5, FR-08.1 to FR-08.3). */
public class DeliveryProcessor {

    private final IReminderStore store;
    private final IMembershipCurrent membership;
    private final IMessageSender sender;
    private final IDeliveryStatusReader statusReader;

    public DeliveryProcessor(IReminderStore store, IMembershipCurrent membership,
                             IMessageSender sender, IDeliveryStatusReader statusReader) {
        this.store = Objects.requireNonNull(store);
        this.membership = Objects.requireNonNull(membership);
        this.sender = Objects.requireNonNull(sender);
        this.statusReader = Objects.requireNonNull(statusReader);
    }

    /** Message 1: release a due reminder only if the expiry date is still current, then send it. */
    public Optional<MessageRecord> releaseDue(String jobId) {
        ReminderJob job = store.findJob(jobId)                                 // 1.1
                .orElseThrow(() -> new IllegalArgumentException("Unknown reminder " + jobId));
        String memberId = job.getKey().memberId();
        Optional<LocalDate> current = membership.currentExpiry(memberId);      // 1.2
        if (current.isEmpty() || !current.get().equals(job.getKey().expiryDate())) {
            job.cancel();                                                      // FR-07.5
            store.saveJob(job);
            return Optional.empty();
        }
        job.release();                                                         // 1.3
        MessageRecord message = new MessageRecord(store.nextMessageId(), memberId,   // 1.4
                "Your GymArena membership expires on "
                        + job.getKey().expiryDate().format(DateTimeFormatter.ISO_LOCAL_DATE) + ".");
        submit(message, membership.whatsappNumber(memberId));                  // 1.5, 1.6
        store.saveJob(job);                                                    // 1.7
        store.saveMessage(message);                                            // 1.8
        return Optional.of(message);
    }

    /** Message 2: provider delivery acknowledgement (FR-08.2). */
    public MessageRecord onDelivered(String messageId) {
        MessageRecord message = load(messageId);
        message.delivered();
        store.saveMessage(message);
        return message;
    }

    /**
     * AC-15.2: the provider reported that an accepted message failed. The status follows the
     * acknowledgement; nothing is resent automatically (AC-15.3).
     */
    public MessageRecord onProviderFailed(String messageId) {
        MessageRecord message = load(messageId);
        message.failed();
        store.saveMessage(message);
        return message;
    }

    /** Message 3: staff retry of a failed message (FR-08.3). */
    public MessageRecord retry(String messageId) {
        MessageRecord message = load(messageId);
        boolean confirmed = message.getProviderMessageId() != null
                && statusReader.isConfirmedSent(message.getProviderMessageId());
        message.retry(confirmed);
        submit(message, membership.whatsappNumber(message.getMemberId()));
        store.saveMessage(message);
        return message;
    }

    private void submit(MessageRecord message, String number) {
        try {
            message.accepted(sender.send(number, message.getText()));
        } catch (MessageSendException e) {
            message.failed();
        }
    }

    private MessageRecord load(String messageId) {
        return store.findMessage(messageId)
                .orElseThrow(() -> new IllegalArgumentException("Unknown message " + messageId));
    }
}
