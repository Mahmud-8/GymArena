package com.gymarena.tracking;

/** Strategy for one exercise: tells the phase of the movement cycle in a frame (Open/Closed, PM1 2.1). */
public interface IExerciseCycle {
    String exercise();

    CyclePhase phaseOf(PoseFrame frame);
}
