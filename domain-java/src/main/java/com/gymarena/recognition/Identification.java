package com.gymarena.recognition;

import java.util.Optional;

/**
 * Result of a face identification step: either a suggested member to confirm, or a request to
 * use the member code (FR-12.1, FR-12.3).
 */
public record Identification(Optional<String> suggestedMemberId, boolean memberCodeRequired) {

    static Identification suggest(String memberId) {
        return new Identification(Optional.of(memberId), false);
    }

    static Identification useMemberCode() {
        return new Identification(Optional.empty(), true);
    }
}
