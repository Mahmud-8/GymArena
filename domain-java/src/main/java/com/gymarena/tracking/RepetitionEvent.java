package com.gymarena.tracking;

import java.time.Instant;

/** Accepted repetition linked to the confirmed participant and the current session (FR-01.3). */
public record RepetitionEvent(String sessionId, String memberId, String position, int count, Instant acceptedAt) {
}
