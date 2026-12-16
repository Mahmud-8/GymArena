package com.gymarena.recognition;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;

/** Test fixtures: member Omar Adel (MBR-0042, code GA-7Q4K) at the kiosk camera. */
final class RecognitionFixtures {

    static final String MEMBER_ID = "MBR-0042";
    static final String CODE = "GA-7Q4K";
    static final Instant NOW = Instant.parse("2026-11-22T09:30:00Z");
    static final Clock CLOCK = Clock.fixed(NOW, ZoneOffset.UTC);
    static final double MIN_QUALITY = 0.7;
    static final double MIN_CONFIDENCE = 0.85;

    private RecognitionFixtures() {
    }

    static MemberSummary omar() {
        return new MemberSummary(MEMBER_ID, "Omar Adel", CODE);
    }

    /** Clear frontal face, quality 0.92. */
    static FaceSample goodSample() {
        return new FaceSample("tmpl-omar-v1", 0.92);
    }

    /** Blurred face, quality 0.55. */
    static FaceSample blurredSample() {
        return new FaceSample("tmpl-blur", 0.55);
    }

    static FaceEnrollment agreed() {
        return FaceEnrollment.agree(MEMBER_ID, true, NOW);
    }

    static FaceEnrollment enrolled() {
        FaceEnrollment e = agreed();
        e.storeReference(goodSample(), MIN_QUALITY);
        return e;
    }
}
