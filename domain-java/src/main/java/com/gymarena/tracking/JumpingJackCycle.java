package com.gymarena.tracking;

/** Jumping jack: arms down and feet together is START, arms up and feet apart is END (FR-01.2). */
public class JumpingJackCycle implements IExerciseCycle {

    @Override
    public String exercise() {
        return "JUMPING_JACK";
    }

    @Override
    public CyclePhase phaseOf(PoseFrame frame) {
        if (!frame.armsUp() && !frame.feetApart()) {
            return CyclePhase.START;
        }
        if (frame.armsUp() && frame.feetApart()) {
            return CyclePhase.END;
        }
        return CyclePhase.BETWEEN;
    }
}
