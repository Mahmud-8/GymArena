package com.gymarena.membership;

import java.time.LocalDate;
import java.util.Objects;

/**
 * One row of the membership overview (AC-06.1): member, expiry, current state and the date of
 * the latest recorded renewal, or null when the membership was never renewed.
 */
public record MembershipOverviewRow(String memberId, LocalDate expiryDate, MembershipStatus status,
                                    LocalDate lastRenewedOn) {

    public MembershipOverviewRow {
        Objects.requireNonNull(memberId, "memberId");
        Objects.requireNonNull(expiryDate, "expiryDate");
        Objects.requireNonNull(status, "status");
    }
}
