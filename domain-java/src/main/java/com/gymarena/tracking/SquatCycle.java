package com.gymarena.tracking;

/** Squat: standing (knee angle >= 160) is START, bottom (knee angle <= 90) is END (FR-01.1). */
public class SquatCycle implements IExerciseCycle {

    static final double STANDING_ANGLE = 160;
    static final double BOTTOM_ANGLE = 90;

    @Override
    public String exercise() {
        return "SQUAT";
    }

    @Override
    public CyclePhase phaseOf(PoseFrame frame) {
        if (frame.kneeAngle() >= STANDING_ANGLE) {
            return CyclePhase.START;
        }
        if (frame.kneeAngle() <= BOTTOM_ANGLE) {
            return CyclePhase.END;
        }
        return CyclePhase.BETWEEN;
    }
}
