package com.gymarena.membership;

import static com.gymarena.membership.RenewalFixtures.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

import java.time.LocalDate;
import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InOrder;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** Scenario "Record a membership renewal": mocks = collaboration diagram messages 1.1 to 1.5. */
@ExtendWith(MockitoExtension.class)
class RenewalProcessorTest {

    @Mock IMemberLookup memberLookup;      // :MemberProfileClient
    @Mock IMembershipStore store;          // :SqlMembershipStore
    @Mock IRenewalFeed renewalFeed;        // :RenewalOutbox

    RenewalProcessor processor;
    Membership m42;

    @BeforeEach
    void setUp() {
        processor = new RenewalProcessor(memberLookup, store, renewalFeed, CLOCK);
        m42 = activeMembership();
    }

    @Test
    @DisplayName("TC-MBS-01: 1: renew() sends 1.1 exists, 1.2 findByMemberId, 1.4 saveRenewal, 1.5 publish in order")
    void TC_MBS_01_renewFollowsCollaborationMessages() {
        when(memberLookup.exists(MEMBER_ID)).thenReturn(true);
        when(store.findByMemberId(MEMBER_ID)).thenReturn(Optional.of(m42));

        RenewalRecord record = processor.renew(MEMBER_ID, REVISED_EXPIRY, STAFF_ID);

        assertEquals(expectedRecord(), record);
        assertEquals(REVISED_EXPIRY, m42.getExpiryDate());
        assertEquals(MembershipStatus.ACTIVE, m42.getStatus());

        InOrder order = inOrder(memberLookup, store, renewalFeed);
        order.verify(memberLookup).exists(MEMBER_ID);
        order.verify(store).findByMemberId(MEMBER_ID);
        order.verify(store).saveRenewal(m42, expectedRecord());
        order.verify(renewalFeed).publish(new RenewalChanged(MEMBER_ID, CURRENT_EXPIRY, REVISED_EXPIRY));
        verifyNoMoreInteractions(memberLookup, store, renewalFeed);
    }

    @Test
    @DisplayName("TC-MBS-02: Renewing an expired membership makes it ACTIVE again and is published once")
    void TC_MBS_02_renewExpiredMembership() {
        Membership expired = expiredMembership();
        when(memberLookup.exists(MEMBER_ID)).thenReturn(true);
        when(store.findByMemberId(MEMBER_ID)).thenReturn(Optional.of(expired));

        processor.renew(MEMBER_ID, REVISED_EXPIRY, STAFF_ID);

        assertEquals(MembershipStatus.ACTIVE, expired.getStatus());
        verify(renewalFeed, times(1)).publish(any());
    }

    @Test
    @DisplayName("TC-MBS-03: Unknown member: stops after 1.1, nothing saved or published")
    void TC_MBS_03_unknownMember() {
        when(memberLookup.exists("MBR-9999")).thenReturn(false);

        assertThrows(MemberNotFoundException.class,
                () -> processor.renew("MBR-9999", REVISED_EXPIRY, STAFF_ID));
        verifyNoInteractions(store, renewalFeed);
    }

    @Test
    @DisplayName("TC-MBS-04: Member without a membership record is rejected before any save")
    void TC_MBS_04_missingMembership() {
        when(memberLookup.exists(MEMBER_ID)).thenReturn(true);
        when(store.findByMemberId(MEMBER_ID)).thenReturn(Optional.empty());

        assertThrows(IllegalStateException.class,
                () -> processor.renew(MEMBER_ID, REVISED_EXPIRY, STAFF_ID));
        verify(store, never()).saveRenewal(any(), any());
        verifyNoInteractions(renewalFeed);
    }

    @Test
    @DisplayName("TC-MBS-05: Invalid revised date: guard fails, no saveRenewal and no publish")
    void TC_MBS_05_invalidRevisedDate() {
        when(memberLookup.exists(MEMBER_ID)).thenReturn(true);
        when(store.findByMemberId(MEMBER_ID)).thenReturn(Optional.of(m42));

        assertThrows(IllegalArgumentException.class,
                () -> processor.renew(MEMBER_ID, LocalDate.of(2026, 11, 1), STAFF_ID));
        assertEquals(CURRENT_EXPIRY, m42.getExpiryDate());
        verify(store, never()).saveRenewal(any(), any());
        verifyNoInteractions(renewalFeed);
    }

    @Test
    @DisplayName("TC-MBS-06: RenewalProcessor needs all its collaborators")
    void TC_MBS_06_constructorRejectsMissingCollaborators() {
        assertThrows(NullPointerException.class, () -> new RenewalProcessor(null, store, renewalFeed, CLOCK));
    }

    @Test
    @DisplayName("TC-MBS-27: AC-08.1 the published change carries the member id and the revised expiry")
    void TC_MBS_27_publishedChange() {
        when(memberLookup.exists(MEMBER_ID)).thenReturn(true);
        when(store.findByMemberId(MEMBER_ID)).thenReturn(Optional.of(m42));

        processor.renew(MEMBER_ID, REVISED_EXPIRY, STAFF_ID);

        verify(renewalFeed).publish(new RenewalChanged(MEMBER_ID, CURRENT_EXPIRY, REVISED_EXPIRY));
    }

    @Test
    @DisplayName("TC-MBS-28: AC-08.2 a renewal save that fails publishes no renewal event")
    void TC_MBS_28_failedSavePublishesNothing() {
        when(memberLookup.exists(MEMBER_ID)).thenReturn(true);
        when(store.findByMemberId(MEMBER_ID)).thenReturn(Optional.of(m42));
        doThrow(new IllegalStateException("database unavailable")).when(store).saveRenewal(any(), any());

        assertThrows(IllegalStateException.class, () -> processor.renew(MEMBER_ID, REVISED_EXPIRY, STAFF_ID));

        verifyNoInteractions(renewalFeed);
    }

    @Test
    @DisplayName("TC-MBS-29: AC-08.3 after a restart the stored renewal restores the revised expiry as ACTIVE")
    void TC_MBS_29_restartKeepsRevisedExpiry() {
        RenewalRecord record = expectedRecord();
        Membership restored = Membership.restore(MEMBER_ID, WHATSAPP, START, record.revisedExpiry(), TODAY);

        assertEquals(REVISED_EXPIRY, restored.getExpiryDate());
        assertEquals(MembershipStatus.ACTIVE, restored.getStatus());
        assertEquals(RenewalChanged.from(record), new RenewalChanged(MEMBER_ID, CURRENT_EXPIRY, REVISED_EXPIRY));
    }
}
