package com.gymarena.membership;

import static com.gymarena.membership.RenewalFixtures.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import java.time.Instant;
import java.time.LocalDate;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** US-06 / GYM-20 "Review membership expiry and renewal status": mock = the overview read port. */
@ExtendWith(MockitoExtension.class)
class MembershipOverviewTest {

    @Mock IMembershipOverviewReader reader;     // :SqlMembershipStore

    MembershipOverview overview;

    Membership active = activeMembership();                                       // expires 2026-11-30
    Membership expired = Membership.restore("MBR-0007", "+201000000007", START, LocalDate.of(2026, 10, 31), TODAY);
    Membership later = Membership.restore("MBR-0099", "+201000000099", START, LocalDate.of(2027, 1, 15), TODAY);
    Membership none = new Membership("MBR-0100", "+201000000100");

    @BeforeEach
    void setUp() {
        overview = new MembershipOverview(reader, CLOCK);
    }

    @Test
    @DisplayName("TC-MBS-24: AC-06.1 each row shows member, expiry, current state and recorded renewal date")
    void TC_MBS_24_overviewRows() {
        when(reader.findAllMemberships()).thenReturn(List.of(later, active, expired, none));
        when(reader.latestRenewal("MBR-0042")).thenReturn(Optional.of(
                new RenewalRecord("MBR-0042", LocalDate.of(2026, 8, 31), CURRENT_EXPIRY, STAFF_ID,
                        Instant.parse("2026-09-02T09:00:00Z"))));
        when(reader.latestRenewal("MBR-0007")).thenReturn(Optional.empty());
        when(reader.latestRenewal("MBR-0099")).thenReturn(Optional.empty());

        List<MembershipOverviewRow> rows = overview.overview();

        assertEquals(List.of(
                new MembershipOverviewRow("MBR-0007", LocalDate.of(2026, 10, 31), MembershipStatus.EXPIRED, null),
                new MembershipOverviewRow("MBR-0042", CURRENT_EXPIRY, MembershipStatus.ACTIVE, LocalDate.of(2026, 9, 2)),
                new MembershipOverviewRow("MBR-0099", LocalDate.of(2027, 1, 15), MembershipStatus.ACTIVE, null)),
                rows);
        verify(reader, never()).latestRenewal("MBR-0100");                    // no subscription, no row
    }

    @Test
    @DisplayName("TC-MBS-25: AC-06.2 the expiry filter is inclusive at both ends")
    void TC_MBS_25_inclusiveFilter() {
        when(reader.findAllMemberships()).thenReturn(List.of(later, active, expired));
        when(reader.latestRenewal(anyString())).thenReturn(Optional.empty());

        List<MembershipOverviewRow> rows = overview.expiringBetween(LocalDate.of(2026, 10, 31), CURRENT_EXPIRY);

        assertEquals(List.of("MBR-0007", "MBR-0042"), rows.stream().map(MembershipOverviewRow::memberId).toList());
        assertTrue(overview.expiringBetween(LocalDate.of(2026, 12, 1), LocalDate.of(2026, 12, 31)).isEmpty());
    }

    @Test
    @DisplayName("TC-MBS-26: AC-06.2 an empty or reversed range is rejected before reading")
    void TC_MBS_26_invalidRange() {
        assertThrows(IllegalArgumentException.class,
                () -> overview.expiringBetween(CURRENT_EXPIRY, LocalDate.of(2026, 11, 1)));
        assertThrows(NullPointerException.class, () -> overview.expiringBetween(null, CURRENT_EXPIRY));
        verifyNoInteractions(reader);
        assertThrows(NullPointerException.class, () -> new MembershipOverviewRow("MBR-1", null, MembershipStatus.ACTIVE, null));
    }
}
