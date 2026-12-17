package com.gymarena.recognition;

import java.util.Optional;

/** Persistence port realized by SqlRecognitionStore (face_enrollments, face_references). */
public interface IRecognitionStore {
    Optional<FaceEnrollment> findEnrollment(String memberId);

    void save(FaceEnrollment enrollment);
}
