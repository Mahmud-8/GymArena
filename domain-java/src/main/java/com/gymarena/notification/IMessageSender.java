package com.gymarena.notification;

/** Port to the WhatsApp provider (IWhatsAppGateway); returns the provider message id. */
public interface IMessageSender {
    String send(String number, String text) throws MessageSendException;
}
