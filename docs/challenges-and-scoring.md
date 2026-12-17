# Challenges and scoring: approved targets and single scores

This slice implements US-27/GYM-33 (FR-13.4, FR-14.2 to FR-14.5) in `services/challenge-service` and US-30/GYM-43 (FR-15.1 to FR-15.5, FR-16.3) in `services/scoring-service`. The rules match the Java domain model in `domain-java/src/main/java/com/gymarena/challenge` and `.../scoring`.

Challenge Management reads the member's scored results from Score Management through its API (`GET /api/scoring/members/{id}/history`), never its database. Notification Management reads `GET /api/scoring/members/{id}/approved-summary` for the follow-up of US-16.

## Rules

**Challenges (US-27)**
- **AC-27.1.** After a trainer approves a level (`assessments`, `level_approvals`, `current_levels`), the next challenge is the newest approved rule version for that level: target, active time, points and deduction. Without an approved level the request is refused (409) and nothing is assigned. The member does not register again.
- **AC-27.2.** Two consecutive valid completed results at the current level that all reach the target step up one level; two that all miss step down one level. Mixed results keep the target. The level never leaves one level of the trainer-approved level, and it must have approved rules.
- **AC-27.3.** Incomplete and stopped attempts (tracking fault, discomfort or a stop) never change the target. Only `VALID_COMPLETED` results count.
- A new trainer approval resets the basis: adaptation starts again from the newly approved level.

**Scoring (US-30)**
- **Points.** A valid completed outcome gives the completion points to a participant who reached the target, the timeout deduction to one who did not when the time limit was reached, and nothing otherwise. Incomplete and stopped outcomes give no points.
- **AC-30.1.** Each session is scored once. The outcome's fingerprint is stored in `processed_sessions` under a per-session advisory lock; a redelivered or replayed outcome returns the stored receipt (`applied: false`) and adds no second adjustment. A different outcome for an already scored session is refused (409).
- **AC-30.2.** A valid 1v1 has a winner or a tie by the fixed winner rule: `FIRST_TO_TARGET` (earliest time to the target, reaching it beats not reaching it) or `MOST_REPETITIONS`.
- **AC-30.3.** An incomplete or stopped competition has `NO_AUTOMATIC_WINNER` and no points.
- Ranked valid outcomes update `leaderboard_points` and write one `POINTS_UPDATED` event to the leaderboard outbox in the same transaction.

## API

| Method/path | Behavior |
| --- | --- |
| GET `/api/challenges/rules?exercise=` | The trainer-approved rule in force for each level. |
| POST `/api/challenges/members/{member_id}/assessments` | A trainer records an observation and approves a level (422 if the level has no approved rules). |
| POST `/api/challenges/members/{member_id}/next` | The next approved challenge, with the adaptation and its reason. |
| POST `/api/scoring/outcomes` | Scores a finalized outcome: 201 the first time, 200 with `applied: false` on redelivery, 409 if it differs. |
| GET `/api/scoring/sessions/{session_id}` | The stored receipt of a scored session. |
| GET `/api/scoring/members/{member_id}/approved-summary` | Approved sessions, points, wins and the last result. 404 means no recorded camera session. |
| GET `/api/scoring/members/{member_id}/history?exercise=` | Scored results, newest first (used by Challenge Management). |
| GET `/api/scoring/leaderboard` | The overall leaderboard (`overall_leaderboard` view). |

## Checks

- `tests/unit/test_challenge_service.py`: TC-CHL-10 to TC-CHL-20.
- `tests/unit/test_scoring_service.py`: TC-SCR-10 to TC-SCR-20.
- `tests/smoke_challenge_scoring.py`: runs against the Compose stack across Challenge, Score, Membership and Notification Management, including AC-16.1 end to end.
