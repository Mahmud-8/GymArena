package com.gymarena.session;

public enum InterruptionReason {
    TRACKING_LOST,
    POSITION_SWAP_UNCERTAIN,
    DISCOMFORT,
    /** The application restarted while the attempt was live (AC-12.3). */
    APPLICATION_RESTART
}
