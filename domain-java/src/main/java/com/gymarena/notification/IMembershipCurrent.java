package com.gymarena.notification;

import java.time.LocalDate;
import java.util.Optional;

/** Narrow port to Membership Management (IMembership): current expiry and WhatsApp number. */
public interface IMembershipCurrent {
    Optional<LocalDate> currentExpiry(String memberId);

    String whatsappNumber(String memberId);
}
