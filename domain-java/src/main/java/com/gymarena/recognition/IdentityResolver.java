package com.gymarena.recognition;

import java.util.Objects;
import java.util.Optional;

/** Control class for "Identify a returning member" (FR-12.1 to FR-12.4). */
public class IdentityResolver {

    private final ICameraFrames camera;
    private final IFaceMatcher matcher;
    private final IMemberAccess members;
    private final double minQuality;
    private final double minConfidence;

    public IdentityResolver(ICameraFrames camera, IFaceMatcher matcher, IMemberAccess members,
                            double minQuality, double minConfidence) {
        this.camera = Objects.requireNonNull(camera);
        this.matcher = Objects.requireNonNull(matcher);
        this.members = Objects.requireNonNull(members);
        this.minQuality = minQuality;
        this.minConfidence = minConfidence;
    }

    /** Message 1: suggest a profile only for a good-quality, confident match (FR-12.1, FR-12.3). */
    public Identification suggest() {
        FaceSample sample = camera.captureFace();                              // 1.1
        if (sample.quality() < minQuality) {
            return Identification.useMemberCode();
        }
        Optional<FaceMatch> match = matcher.bestMatch(sample);                 // 1.2
        if (match.isEmpty() || match.get().confidence() < minConfidence) {
            return Identification.useMemberCode();
        }
        return Identification.suggest(match.get().memberId());                 // 1.3
    }

    /** Message 2: the profile is retrieved only after the member confirms the suggestion (FR-12.2). */
    public Optional<MemberSummary> confirm(String suggestedMemberId, boolean confirmedByMember) {
        if (!confirmedByMember) {
            return Optional.empty();                                           // fall back to member code
        }
        return members.findById(suggestedMemberId);                            // 2.1
    }

    /** Message 3: member-code identification without staff help (FR-12.4). */
    public Optional<MemberSummary> identifyByCode(String memberCode) {
        if (memberCode == null || memberCode.isBlank()) {
            return Optional.empty();
        }
        return members.findByCode(memberCode.trim().toUpperCase());            // 3.1
    }
}
