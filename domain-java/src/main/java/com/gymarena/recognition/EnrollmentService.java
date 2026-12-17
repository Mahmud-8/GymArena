package com.gymarena.recognition;

import java.time.Clock;
import java.util.Objects;

/** Control class for "Enroll a face with the member's agreement" (FR-11). */
public class EnrollmentService {

    static final double MIN_QUALITY = 0.7;

    private final IMemberAccess members;
    private final ICameraFrames camera;
    private final IRecognitionStore store;
    private final Clock clock;

    public EnrollmentService(IMemberAccess members, ICameraFrames camera, IRecognitionStore store, Clock clock) {
        this.members = Objects.requireNonNull(members);
        this.camera = Objects.requireNonNull(camera);
        this.store = Objects.requireNonNull(store);
        this.clock = Objects.requireNonNull(clock);
    }

    /** Message 1. */
    public FaceEnrollment enroll(String memberId, boolean agreed) {
        if (!members.exists(memberId)) {                                       // 1.1
            throw new IllegalArgumentException("Unknown member " + memberId);
        }
        FaceEnrollment enrollment = FaceEnrollment.agree(memberId, agreed, clock.instant()); // 1.2
        FaceSample sample = camera.captureFace();                              // 1.3
        enrollment.storeReference(sample, MIN_QUALITY);                        // 1.4
        store.save(enrollment);                                                // 1.5
        return enrollment;
    }

    /** Message 2: the member withdraws agreement and the reference is removed (FR-11.3). */
    public FaceEnrollment withdraw(String memberId) {
        FaceEnrollment enrollment = store.findEnrollment(memberId)             // 2.1
                .orElseThrow(() -> new IllegalArgumentException("No enrollment for " + memberId));
        enrollment.withdraw(clock.instant());                                  // 2.2
        store.save(enrollment);                                                // 2.3
        return enrollment;
    }
}
