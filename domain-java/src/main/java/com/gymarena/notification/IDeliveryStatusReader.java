package com.gymarena.notification;

/** Port to the WhatsApp provider: was a message already confirmed as sent (FR-08.3)? */
public interface IDeliveryStatusReader {
    boolean isConfirmedSent(String providerMessageId);
}
