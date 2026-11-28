package com.gymarena.recognition;

import static com.gymarena.recognition.RecognitionFixtures.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InOrder;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** Scenario "Enroll a face with the member's agreement": mocks = member client, camera and store. */
@ExtendWith(MockitoExtension.class)
class EnrollmentServiceTest {

    @Mock IMemberAccess members;        // :MemberProfileClient
    @Mock ICameraFrames camera;         // :CameraFrameClient
    @Mock IRecognitionStore store;      // :SqlRecognitionStore

    EnrollmentService service;

    @BeforeEach
    void setUp() {
        service = new EnrollmentService(members, camera, store, CLOCK);
    }

    @Test
    @DisplayName("TC-FRC-01: enroll with agreement sends 1.1 exists, 1.3 captureFace, 1.5 save in order")
    void TC_FRC_01_enrollWithAgreement() {
        when(members.exists(MEMBER_ID)).thenReturn(true);
        when(camera.captureFace()).thenReturn(goodSample());

        FaceEnrollment e = service.enroll(MEMBER_ID, true);

        assertEquals(EnrollmentStatus.ENROLLED, e.getStatus());
        assertEquals("tmpl-omar-v1", e.getFaceReference());
        assertEquals(NOW, e.getAgreedAt());
        InOrder order = inOrder(members, camera, store);
        order.verify(members).exists(MEMBER_ID);
        order.verify(camera).captureFace();
        order.verify(store).save(e);
        verifyNoMoreInteractions(members, camera, store);
    }

    @Test
    @DisplayName("TC-FRC-02: without agreement the camera is never used and nothing is saved")
    void TC_FRC_02_noAgreementNoCamera() {
        when(members.exists(MEMBER_ID)).thenReturn(true);

        assertThrows(IllegalStateException.class, () -> service.enroll(MEMBER_ID, false));
        verifyNoInteractions(camera, store);
    }

    @Test
    @DisplayName("TC-FRC-03: unknown member: camera and store are not used")
    void TC_FRC_03_unknownMember() {
        when(members.exists("MBR-9999")).thenReturn(false);

        assertThrows(IllegalArgumentException.class, () -> service.enroll("MBR-9999", true));
        verifyNoInteractions(camera, store);
    }

    @Test
    @DisplayName("TC-FRC-04: a low-quality face sample is not stored")
    void TC_FRC_04_lowQualityNotStored() {
        when(members.exists(MEMBER_ID)).thenReturn(true);
        when(camera.captureFace()).thenReturn(blurredSample());

        assertThrows(IllegalArgumentException.class, () -> service.enroll(MEMBER_ID, true));
        verify(store, never()).save(any());
    }

    @Test
    @DisplayName("TC-FRC-05: withdrawing agreement removes the face reference (2.1 findEnrollment, 2.2 withdraw, 2.3 save)")
    void TC_FRC_05_withdrawRemovesReference() {
        FaceEnrollment e = enrolled();
        when(store.findEnrollment(MEMBER_ID)).thenReturn(Optional.of(e));

        service.withdraw(MEMBER_ID);

        assertEquals(EnrollmentStatus.WITHDRAWN, e.getStatus());
        assertNull(e.getFaceReference());
        assertEquals(NOW, e.getWithdrawnAt());
        InOrder order = inOrder(store);
        order.verify(store).findEnrollment(MEMBER_ID);
        order.verify(store).save(e);
        verifyNoInteractions(camera, members);
    }

    @Test
    @DisplayName("TC-FRC-06: withdrawing without an enrollment is rejected")
    void TC_FRC_06_withdrawWithoutEnrollment() {
        when(store.findEnrollment(MEMBER_ID)).thenReturn(Optional.empty());

        assertThrows(IllegalArgumentException.class, () -> service.withdraw(MEMBER_ID));
        verify(store, never()).save(any());
    }
}
