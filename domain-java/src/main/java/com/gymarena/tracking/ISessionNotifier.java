package com.gymarena.tracking;

/** Port to Session Management (ISessionControl) for tracking changes (FR-02.1 to FR-02.3). */
public interface ISessionNotifier {
    void trackingLost(String sessionId, String position);

    void trackingRestored(String sessionId, String position);

    /** AC-03.2: participants exchanged positions, so counts cannot be attributed to a member. */
    void attributionUncertain(String sessionId, String position);
}
