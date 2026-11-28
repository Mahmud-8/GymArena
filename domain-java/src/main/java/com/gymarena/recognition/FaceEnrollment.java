package com.gymarena.recognition;

import java.time.Instant;
import java.util.Objects;

/**
 * Agreement and face reference of one member (FR-11). State diagram: [*] -agree-> AGREED
 * -storeReference [quality ok]-> ENROLLED; AGREED or ENROLLED -withdraw / remove reference-> WITHDRAWN.
 */
public class FaceEnrollment {

    private final String memberId;
    private final Instant agreedAt;
    private EnrollmentStatus status = EnrollmentStatus.AGREED;
    private String faceReference;
    private Instant withdrawnAt;

    private FaceEnrollment(String memberId, Instant agreedAt) {
        this.memberId = memberId;
        this.agreedAt = agreedAt;
    }

    /** [*] --agree [member agreed]--> AGREED (FR-11.1). */
    public static FaceEnrollment agree(String memberId, boolean agreed, Instant now) {
        if (memberId == null || memberId.isBlank()) {
            throw new IllegalArgumentException("memberId is required");
        }
        if (!agreed) {
            throw new IllegalStateException("Face enrollment needs the member's agreement");
        }
        return new FaceEnrollment(memberId, Objects.requireNonNull(now));
    }

    /** AGREED --storeReference(sample) [quality >= minimum]--> ENROLLED (FR-11.2). */
    public void storeReference(FaceSample sample, double minQuality) {
        if (status != EnrollmentStatus.AGREED) {
            throw new IllegalStateException("Cannot store a reference in state " + status);
        }
        if (sample.quality() < minQuality) {
            throw new IllegalArgumentException("Face sample quality " + sample.quality() + " is too low");
        }
        faceReference = sample.template();
        status = EnrollmentStatus.ENROLLED;
    }

    /** AGREED or ENROLLED --withdraw / remove reference--> WITHDRAWN (FR-11.3). */
    public void withdraw(Instant now) {
        if (status == EnrollmentStatus.WITHDRAWN) {
            throw new IllegalStateException("Agreement already withdrawn");
        }
        faceReference = null;
        withdrawnAt = now;
        status = EnrollmentStatus.WITHDRAWN;
    }

    public String getMemberId() { return memberId; }
    public Instant getAgreedAt() { return agreedAt; }
    public EnrollmentStatus getStatus() { return status; }
    public String getFaceReference() { return faceReference; }
    public Instant getWithdrawnAt() { return withdrawnAt; }
}
