package com.gymarena.scoring;

import java.util.Optional;

/** Narrow port to Session Management (ISessionControl), realized by SessionOutcomeClient. */
public interface ISessionOutcomeReader {
    Optional<SessionOutcome> findOutcome(String sessionId);
}
