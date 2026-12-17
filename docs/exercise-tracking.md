# Exercise tracking: counts, cues and pause recovery

This slice implements US-02/GYM-38 (FR-01.4, FR-01.5) and US-04/GYM-37 (FR-02.3 to FR-02.5) in `services/exercise-tracking-service`. The rules match the Java domain model in `domain-java/src/main/java/com/gymarena/tracking`.

Run `docker compose up -d --build --wait`, then open <http://localhost:8101/display/>. The session display starts a 1v1 session (position 1 squats, position 2 jumping jacks). It replays recorded pose features for each move, so the rules can be checked without a camera.

## Rules

- **Cycle phases.** Phases come from the stored exercise version (`exercise_configs` and `phase_rules`). For a squat, a knee angle of at least 160° is START and at most 90° is END. For a jumping jack, arms down with feet together is START, and arms up with feet apart is END.
- **Counting.** The counter moves WAITING_FOR_START → CYCLE_STARTED → END_REACHED. The next START accepts one repetition, and that repetition changes only that position's count (AC-02.1).
- **Reliability.** Landmark visibility below the version's `min_visibility` (0.60) means tracking is lost. The unfinished cycle is discarded, and TRACKING_LOST is reported once.
- **Cues (AC-02.2).** A cue needs visibility of at least 0.80. Evidence between 0.60 and 0.80 is enough to count but gives no correction.
  - SQUAT_DEPTH: the member returned to standing after going below 140° without reaching the bottom.
  - ARMS_UP: feet apart with arms down.
- **Pause (AC-04.1).** The partial cycle of every position is discarded, and no repetition is accepted while paused.
- **Recovery (AC-04.2).** When the last lost position is tracked again, SESSION_RELIABLE is reported. Counting still waits for session control to resume, and resume is refused (409) while any position is lost.
- **After resume (AC-04.3).** A new full cycle is exactly one repetition.

All positions of a session change inside one transaction under a session advisory lock. Several replicas therefore keep one consistent counter per position. Accepted repetitions are stored in `accepted_repetitions`, events in `tracking_diagnostics`, and the Prometheus counter `gymarena_repetitions_accepted_total{exercise,position}` counts them.

## API

| Method/path | Behavior |
| --- | --- |
| POST `/api/tracking/sessions/{session_id}/participants` | Assigns `position` (1 or 2), `member_id` and `exercise`. Returns 201 for a new assignment and 200 for the same one again. Returns 409 when the position or the member is already assigned differently. |
| POST `/api/tracking/sessions/{session_id}/participants/{position}/frames` | Pose features of one frame (`knee_angle`, `arms_up`, `feet_apart`, `visibility`). Returns the count, `repetition_accepted`, the cue and the events. |
| POST `/api/tracking/sessions/{session_id}/pause` | Session control pauses counting and discards partial cycles. |
| POST `/api/tracking/sessions/{session_id}/resume` | Resumes counting. Returns 409 while a position is not tracked. |
| GET `/api/tracking/sessions/{session_id}` | Counts, reliability, last cue per position, and the latest diagnostics. |

The camera adapter (MediaPipe Pose Landmarker) that produces the pose features is outside this slice. The display's recorded moves stand in for it.

## Checks

- `tests/unit/test_exercise_tracking.py`: TC-ETS-10 to TC-ETS-28 cover the domain rules, the use cases, the HTTP API and the SQL adapter.
- `tests/smoke_tracking.py`: runs against the Compose stack. It checks counting, cues, pause recovery, the refused resume, and persistence across a service restart.
