package com.gymarena.membership;

import java.time.Clock;
import java.time.LocalDate;
import java.util.Comparator;
import java.util.List;
import java.util.Objects;

/** Control class for "Review membership expiry and renewal status" (US-06 / GYM-20, FR-03.3, FR-03.4). */
public class MembershipOverview {

    private final IMembershipOverviewReader reader;
    private final Clock clock;

    public MembershipOverview(IMembershipOverviewReader reader, Clock clock) {
        this.reader = Objects.requireNonNull(reader);
        this.clock = Objects.requireNonNull(clock);
    }

    /** AC-06.1: every subscribed membership with its current state, soonest expiry first. */
    public List<MembershipOverviewRow> overview() {
        LocalDate today = LocalDate.now(clock);
        return reader.findAllMemberships().stream()
                .filter(m -> m.getStatus() != MembershipStatus.NO_SUBSCRIPTION)
                .map(m -> row(m, today))
                .sorted(Comparator.comparing(MembershipOverviewRow::expiryDate)
                        .thenComparing(MembershipOverviewRow::memberId))
                .toList();
    }

    /** AC-06.2: only memberships whose expiry lies in the inclusive range [from, to]. */
    public List<MembershipOverviewRow> expiringBetween(LocalDate from, LocalDate to) {
        Objects.requireNonNull(from, "from");
        Objects.requireNonNull(to, "to");
        if (to.isBefore(from)) {
            throw new IllegalArgumentException("The end of the expiry range must not be before its start");
        }
        return overview().stream()
                .filter(r -> !r.expiryDate().isBefore(from) && !r.expiryDate().isAfter(to))
                .toList();
    }

    private MembershipOverviewRow row(Membership membership, LocalDate today) {
        MembershipStatus status = membership.checkExpiry(today);
        LocalDate renewedOn = reader.latestRenewal(membership.getMemberId())
                .map(r -> LocalDate.ofInstant(r.recordedAt(), clock.getZone()))
                .orElse(null);
        return new MembershipOverviewRow(membership.getMemberId(), membership.getExpiryDate(), status, renewedOn);
    }
}
