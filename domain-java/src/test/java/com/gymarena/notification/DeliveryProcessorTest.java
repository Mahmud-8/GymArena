package com.gymarena.notification;

import static com.gymarena.notification.NotificationFixtures.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.*;

import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InOrder;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** Scenario "Release and deliver a renewal reminder": mocks = store, membership client and WhatsApp client. */
@ExtendWith(MockitoExtension.class)
class DeliveryProcessorTest {

    @Mock IReminderStore store;                 // :SqlNotificationStore
    @Mock IMembershipCurrent membership;        // :MembershipClient
    @Mock IMessageSender sender;                // :WhatsAppClient
    @Mock IDeliveryStatusReader statusReader;   // :WhatsAppClient

    DeliveryProcessor processor;

    @BeforeEach
    void setUp() {
        processor = new DeliveryProcessor(store, membership, sender, statusReader);
    }

    @Test
    @DisplayName("TC-NOT-05: releaseDue sends 1.1 findJob, 1.2 currentExpiry, 1.4 nextMessageId, 1.5 whatsappNumber, 1.6 send, 1.7 saveJob, 1.8 saveMessage")
    void TC_NOT_05_releaseAndSend() throws Exception {
        ReminderJob rj501 = pendingJob();
        when(store.findJob("RJ-501")).thenReturn(Optional.of(rj501));
        when(membership.currentExpiry(MEMBER_ID)).thenReturn(Optional.of(EXPIRY));
        when(store.nextMessageId()).thenReturn("MSG-9001");
        when(membership.whatsappNumber(MEMBER_ID)).thenReturn(PHONE);
        when(sender.send(PHONE, TEXT)).thenReturn("wamid-1");

        MessageRecord msg = processor.releaseDue("RJ-501").orElseThrow();

        assertEquals(JobStatus.RELEASED, rj501.getStatus());
        assertEquals(MessageStatus.ACCEPTED, msg.getStatus());
        assertEquals("wamid-1", msg.getProviderMessageId());
        assertEquals(MEMBER_ID, msg.getMemberId());
        InOrder order = inOrder(store, membership, sender);
        order.verify(store).findJob("RJ-501");
        order.verify(membership).currentExpiry(MEMBER_ID);
        order.verify(store).nextMessageId();
        order.verify(membership).whatsappNumber(MEMBER_ID);
        order.verify(sender).send(PHONE, TEXT);
        order.verify(store).saveJob(rj501);
        order.verify(store).saveMessage(msg);
        verifyNoMoreInteractions(store, membership, sender);
        verifyNoInteractions(statusReader);
    }

    @Test
    @DisplayName("TC-NOT-06: expiry date changed since scheduling: reminder cancelled, nothing sent")
    void TC_NOT_06_expiryChangedCancels() {
        ReminderJob rj501 = pendingJob();
        when(store.findJob("RJ-501")).thenReturn(Optional.of(rj501));
        when(membership.currentExpiry(MEMBER_ID)).thenReturn(Optional.of(REVISED_EXPIRY));

        assertTrue(processor.releaseDue("RJ-501").isEmpty());

        assertEquals(JobStatus.CANCELLED, rj501.getStatus());
        verify(store).saveJob(rj501);
        verify(store, never()).saveMessage(any());
        verifyNoInteractions(sender);
    }

    @Test
    @DisplayName("TC-NOT-07: no current membership: reminder cancelled, nothing sent")
    void TC_NOT_07_noMembershipCancels() {
        ReminderJob rj501 = pendingJob();
        when(store.findJob("RJ-501")).thenReturn(Optional.of(rj501));
        when(membership.currentExpiry(MEMBER_ID)).thenReturn(Optional.empty());

        assertTrue(processor.releaseDue("RJ-501").isEmpty());
        assertEquals(JobStatus.CANCELLED, rj501.getStatus());
        verifyNoInteractions(sender);
    }

    @Test
    @DisplayName("TC-NOT-08: provider refuses the message: it is saved as FAILED")
    void TC_NOT_08_providerRefusalFails() throws Exception {
        when(store.findJob("RJ-501")).thenReturn(Optional.of(pendingJob()));
        when(membership.currentExpiry(MEMBER_ID)).thenReturn(Optional.of(EXPIRY));
        when(store.nextMessageId()).thenReturn("MSG-9001");
        when(membership.whatsappNumber(MEMBER_ID)).thenReturn(PHONE);
        when(sender.send(PHONE, TEXT)).thenThrow(new MessageSendException("number not on WhatsApp"));

        MessageRecord msg = processor.releaseDue("RJ-501").orElseThrow();

        assertEquals(MessageStatus.FAILED, msg.getStatus());
        assertEquals(1, msg.getAttempts());
        assertNull(msg.getProviderMessageId());
        verify(store).saveMessage(msg);
    }

    @Test
    @DisplayName("TC-NOT-09: a delivery acknowledgement marks the message DELIVERED")
    void TC_NOT_09_deliveryAcknowledgement() {
        MessageRecord msg = acceptedMessage();
        when(store.findMessage("MSG-9001")).thenReturn(Optional.of(msg));

        assertEquals(MessageStatus.DELIVERED, processor.onDelivered("MSG-9001").getStatus());
        verify(store).saveMessage(msg);
    }

    @Test
    @DisplayName("TC-NOT-10: staff retry of a failed message that was not confirmed as sent")
    void TC_NOT_10_retryFailedMessage() throws Exception {
        MessageRecord msg = failedMessage();
        when(store.findMessage("MSG-9001")).thenReturn(Optional.of(msg));
        when(statusReader.isConfirmedSent("wamid-1")).thenReturn(false);
        when(membership.whatsappNumber(MEMBER_ID)).thenReturn(PHONE);
        when(sender.send(PHONE, TEXT)).thenReturn("wamid-2");

        processor.retry("MSG-9001");

        assertEquals(MessageStatus.ACCEPTED, msg.getStatus());
        assertEquals("wamid-2", msg.getProviderMessageId());
        assertEquals(2, msg.getAttempts());
        InOrder order = inOrder(statusReader, sender, store);
        order.verify(statusReader).isConfirmedSent("wamid-1");
        order.verify(sender).send(PHONE, TEXT);
        order.verify(store).saveMessage(msg);
    }

    @Test
    @DisplayName("TC-NOT-11: retry is refused when the provider already confirmed the message as sent")
    void TC_NOT_11_retryRefusedWhenConfirmed() throws Exception {
        MessageRecord msg = failedMessage();
        when(store.findMessage("MSG-9001")).thenReturn(Optional.of(msg));
        when(statusReader.isConfirmedSent("wamid-1")).thenReturn(true);

        assertThrows(IllegalStateException.class, () -> processor.retry("MSG-9001"));
        assertEquals(MessageStatus.FAILED, msg.getStatus());
        verify(sender, never()).send(anyString(), anyString());
        verify(store, never()).saveMessage(any());
    }

    @Test
    @DisplayName("TC-NOT-12: unknown reminder or message id is rejected")
    void TC_NOT_12_unknownIds() {
        when(store.findJob("RJ-404")).thenReturn(Optional.empty());
        when(store.findMessage("MSG-404")).thenReturn(Optional.empty());

        assertThrows(IllegalArgumentException.class, () -> processor.releaseDue("RJ-404"));
        assertThrows(IllegalArgumentException.class, () -> processor.onDelivered("MSG-404"));
        verifyNoInteractions(membership, sender);
    }

    @Test
    @DisplayName("TC-NOT-13: retry of a message that failed before the provider gave an id does not ask the provider")
    void TC_NOT_13_retryWithoutProviderId() throws Exception {
        MessageRecord msg = pendingMessage();
        msg.failed();
        when(store.findMessage("MSG-9001")).thenReturn(Optional.of(msg));
        when(membership.whatsappNumber(MEMBER_ID)).thenReturn(PHONE);
        when(sender.send(PHONE, TEXT)).thenReturn("wamid-3");

        processor.retry("MSG-9001");

        assertEquals(MessageStatus.ACCEPTED, msg.getStatus());
        verifyNoInteractions(statusReader);
    }

    @Test
    @DisplayName("TC-NOT-22: AC-15.2 a provider failure acknowledgement marks the accepted message FAILED, nothing is resent")
    void TC_NOT_22_providerFailureAcknowledgement() throws Exception {
        MessageRecord msg = acceptedMessage();
        when(store.findMessage("MSG-9001")).thenReturn(Optional.of(msg));

        assertEquals(MessageStatus.FAILED, processor.onProviderFailed("MSG-9001").getStatus());

        assertEquals("wamid-1", msg.getProviderMessageId());
        assertEquals(1, msg.getAttempts());
        verify(store).saveMessage(msg);
        verify(sender, never()).send(anyString(), anyString());
        verifyNoInteractions(statusReader);
    }

    @Test
    @DisplayName("TC-NOT-23: AC-15.3 an accepted or delivered message cannot be retried")
    void TC_NOT_23_noRetryOfAcceptedMessage() throws Exception {
        MessageRecord msg = acceptedMessage();
        when(store.findMessage("MSG-9001")).thenReturn(Optional.of(msg));
        when(statusReader.isConfirmedSent("wamid-1")).thenReturn(false);

        assertThrows(IllegalStateException.class, () -> processor.retry("MSG-9001"));

        assertEquals(MessageStatus.ACCEPTED, msg.getStatus());
        verify(sender, never()).send(anyString(), anyString());
        verify(store, never()).saveMessage(any());
    }
}
