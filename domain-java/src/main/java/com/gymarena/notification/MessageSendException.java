package com.gymarena.notification;

/** The WhatsApp provider refused or could not take a message. */
public class MessageSendException extends Exception {
    public MessageSendException(String message) {
        super(message);
    }
}
