package com.gymarena.tracking;

import static com.gymarena.tracking.TrackingFixtures.*;
import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

/** One test per transition of the RepetitionCounter state diagram, plus the exercise strategies. */
class RepetitionCounterStateTest {

    @Nested
    @DisplayName("Valid transitions")
    class Valid {

        @Test
        @DisplayName("TC-EXT-11: [*] -> WAITING_FOR_START with 0 repetitions")
        void TC_EXT_11_initialState() {
            RepetitionCounter c = omarCounter();
            assertEquals(CounterState.WAITING_FOR_START, c.getState());
            assertEquals(0, c.getAcceptedRepetitions());
            assertEquals(OMAR, c.getMemberId());
        }

        @Test
        @DisplayName("TC-EXT-12: WAITING_FOR_START -> CYCLE_STARTED on START")
        void TC_EXT_12_startPhase() {
            RepetitionCounter c = omarCounter();
            assertFalse(c.accept(CyclePhase.START));
            assertEquals(CounterState.CYCLE_STARTED, c.getState());
        }

        @Test
        @DisplayName("TC-EXT-13: CYCLE_STARTED -> END_REACHED on END")
        void TC_EXT_13_endPhase() {
            RepetitionCounter c = omarCounter();
            c.accept(CyclePhase.START);
            assertFalse(c.accept(CyclePhase.END));
            assertEquals(CounterState.END_REACHED, c.getState());
        }

        @Test
        @DisplayName("TC-EXT-14: END_REACHED -> CYCLE_STARTED on START / count + 1")
        void TC_EXT_14_cycleCompleted() {
            RepetitionCounter c = omarCounter();
            c.accept(CyclePhase.START);
            c.accept(CyclePhase.END);
            assertTrue(c.accept(CyclePhase.START));
            assertEquals(CounterState.CYCLE_STARTED, c.getState());
            assertEquals(1, c.getAcceptedRepetitions());
        }

        @Test
        @DisplayName("TC-EXT-15: discardPartialCycle: END_REACHED -> WAITING_FOR_START, count unchanged")
        void TC_EXT_15_discardPartialCycle() {
            RepetitionCounter c = omarCounter();
            c.accept(CyclePhase.START);
            c.accept(CyclePhase.END);
            c.discardPartialCycle();
            assertEquals(CounterState.WAITING_FOR_START, c.getState());
            assertEquals(0, c.getAcceptedRepetitions());
        }
    }

    @Nested
    @DisplayName("Ignored (invalid) events")
    class Invalid {

        @Test
        @DisplayName("TC-EXT-16: WAITING_FOR_START ignores END and BETWEEN")
        void TC_EXT_16_waitingIgnoresEndAndBetween() {
            RepetitionCounter c = omarCounter();
            assertFalse(c.accept(CyclePhase.END));
            assertFalse(c.accept(CyclePhase.BETWEEN));
            assertEquals(CounterState.WAITING_FOR_START, c.getState());
        }

        @Test
        @DisplayName("TC-EXT-17: CYCLE_STARTED ignores START/BETWEEN; END_REACHED ignores END/BETWEEN")
        void TC_EXT_17_noCountWithoutFullCycle() {
            RepetitionCounter c = omarCounter();
            c.accept(CyclePhase.START);
            assertFalse(c.accept(CyclePhase.START));
            assertFalse(c.accept(CyclePhase.BETWEEN));
            assertEquals(CounterState.CYCLE_STARTED, c.getState());
            c.accept(CyclePhase.END);
            assertFalse(c.accept(CyclePhase.END));
            assertFalse(c.accept(CyclePhase.BETWEEN));
            assertEquals(CounterState.END_REACHED, c.getState());
            assertEquals(0, c.getAcceptedRepetitions());
        }

        @Test
        @DisplayName("TC-EXT-18: counter and pose frame reject missing or out-of-range values")
        void TC_EXT_18_invalidInputs() {
            assertThrows(NullPointerException.class, () -> new RepetitionCounter(null, LEFT));
            assertThrows(IllegalArgumentException.class,
                    () -> new PoseFrame(LEFT, 170, false, false, 1.2, T0));
            assertThrows(IllegalArgumentException.class,
                    () -> new PoseFrame(LEFT, 170, false, false, -0.1, T0));
        }
    }

    @Nested
    @DisplayName("Exercise strategies and reliability")
    class Strategies {

        @ParameterizedTest(name = "knee angle {0} -> {1}")
        @CsvSource({"170, START", "160, START", "159, BETWEEN", "120, BETWEEN", "91, BETWEEN", "90, END", "85, END"})
        @DisplayName("TC-EXT-19: SquatCycle phases and the 160 / 90 degree boundaries (parameterized, 7 runs)")
        void TC_EXT_19_squatPhases(double kneeAngle, CyclePhase expected) {
            SquatCycle squat = new SquatCycle();
            assertEquals(expected, squat.phaseOf(new PoseFrame(LEFT, kneeAngle, false, false, 0.9, T0)));
            assertEquals("SQUAT", squat.exercise());
        }

        @ParameterizedTest(name = "armsUp={0}, feetApart={1} -> {2}")
        @CsvSource({"false, false, START", "true, true, END", "true, false, BETWEEN", "false, true, BETWEEN"})
        @DisplayName("TC-EXT-20: JumpingJackCycle phases (parameterized, 4 runs)")
        void TC_EXT_20_jumpingJackPhases(boolean armsUp, boolean feetApart, CyclePhase expected) {
            JumpingJackCycle jack = new JumpingJackCycle();
            assertEquals(expected, jack.phaseOf(new PoseFrame(LEFT, 175, armsUp, feetApart, 0.9, T0)));
            assertEquals("JUMPING_JACK", jack.exercise());
        }

        @Test
        @DisplayName("TC-EXT-21: ReliabilityMonitor threshold 0.6 and invalid thresholds")
        void TC_EXT_21_reliabilityThreshold() {
            ReliabilityMonitor m = monitor();
            assertTrue(m.isReliable(new PoseFrame(LEFT, 170, false, false, 0.60, T0)));
            assertFalse(m.isReliable(new PoseFrame(LEFT, 170, false, false, 0.59, T0)));
            assertThrows(IllegalArgumentException.class, () -> new ReliabilityMonitor(0));
            assertThrows(IllegalArgumentException.class, () -> new ReliabilityMonitor(1.1));
        }
    }
}
