package com.gymarena.tracking;

/** Port to Session Management (ISessionControl) for tracking changes (FR-02.2, FR-02.3). */
public interface ISessionNotifier {
    void trackingLost(String sessionId, String position);

    void trackingRestored(String sessionId, String position);
}
