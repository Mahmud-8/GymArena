package com.gymarena.recognition;

import java.util.Optional;

/** Face matching, realized by OpenCvFaceMatcher. */
public interface IFaceMatcher {
    Optional<FaceMatch> bestMatch(FaceSample sample);
}
