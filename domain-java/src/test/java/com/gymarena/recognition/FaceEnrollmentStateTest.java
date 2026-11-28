package com.gymarena.recognition;

import static com.gymarena.recognition.RecognitionFixtures.*;
import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;

/** One test per transition of the FaceEnrollment state diagram, valid and invalid. */
class FaceEnrollmentStateTest {

    @Nested
    @DisplayName("Valid transitions")
    class Valid {

        @Test
        @DisplayName("TC-FRC-15: [*] -> AGREED when the member agrees")
        void TC_FRC_15_agreed() {
            FaceEnrollment e = agreed();
            assertEquals(EnrollmentStatus.AGREED, e.getStatus());
            assertEquals(MEMBER_ID, e.getMemberId());
            assertNull(e.getFaceReference());
        }

        @Test
        @DisplayName("TC-FRC-16: AGREED -> ENROLLED : storeReference [quality >= 0.7], boundary 0.7 accepted")
        void TC_FRC_16_enrolled() {
            FaceEnrollment e = agreed();
            e.storeReference(new FaceSample("tmpl-edge", 0.70), MIN_QUALITY);
            assertEquals(EnrollmentStatus.ENROLLED, e.getStatus());
            assertEquals("tmpl-edge", e.getFaceReference());
        }

        @Test
        @DisplayName("TC-FRC-17: ENROLLED -> WITHDRAWN and AGREED -> WITHDRAWN remove the reference")
        void TC_FRC_17_withdrawn() {
            FaceEnrollment e = enrolled();
            e.withdraw(NOW);
            assertEquals(EnrollmentStatus.WITHDRAWN, e.getStatus());
            assertNull(e.getFaceReference());
            FaceEnrollment a = agreed();
            a.withdraw(NOW);
            assertEquals(EnrollmentStatus.WITHDRAWN, a.getStatus());
        }
    }

    @Nested
    @DisplayName("Invalid transitions")
    class Invalid {

        @Test
        @DisplayName("TC-FRC-18: [*] -x-> AGREED without agreement or without member id")
        void TC_FRC_18_agreementRequired() {
            assertThrows(IllegalStateException.class, () -> FaceEnrollment.agree(MEMBER_ID, false, NOW));
            assertThrows(IllegalArgumentException.class, () -> FaceEnrollment.agree(" ", true, NOW));
            assertThrows(IllegalArgumentException.class, () -> FaceEnrollment.agree(null, true, NOW));
        }

        @Test
        @DisplayName("TC-FRC-19: storeReference when ENROLLED or WITHDRAWN, and withdraw twice")
        void TC_FRC_19_invalidStoreAndWithdraw() {
            assertThrows(IllegalStateException.class, () -> enrolled().storeReference(goodSample(), MIN_QUALITY));
            FaceEnrollment w = agreed();
            w.withdraw(NOW);
            assertThrows(IllegalStateException.class, () -> w.storeReference(goodSample(), MIN_QUALITY));
            assertThrows(IllegalStateException.class, () -> w.withdraw(NOW));
        }

        @Test
        @DisplayName("TC-FRC-20: quality 0.69 rejected; face sample quality outside 0..1 rejected")
        void TC_FRC_20_qualityBounds() {
            FaceEnrollment e = agreed();
            assertThrows(IllegalArgumentException.class,
                    () -> e.storeReference(new FaceSample("tmpl", 0.69), MIN_QUALITY));
            assertEquals(EnrollmentStatus.AGREED, e.getStatus());
            assertThrows(IllegalArgumentException.class, () -> new FaceSample("tmpl", 1.5));
            assertThrows(IllegalArgumentException.class, () -> new FaceSample("tmpl", -0.1));
        }
    }
}
