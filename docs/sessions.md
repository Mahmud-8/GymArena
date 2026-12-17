# Sessions: solo and 1v1 attempts with a common timer

This slice implements US-09/GYM-34 (FR-05.1, FR-05.2), US-10/GYM-39 (FR-05.3 to FR-05.5), US-11/GYM-40 (FR-06.1 to FR-06.3) and US-12/GYM-41 (FR-06.4 to FR-06.6) in `services/session-service`. The state machine is the same as `ChallengeSession` and `SessionLifecycle` in `domain-java/src/main/java/com/gymarena/session`:

`CREATED -> ACTIVE <-> PAUSED -> VALID_COMPLETED | STOPPED | INCOMPLETE`

Session Management calls three services through their APIs, never their databases:
- Challenge Management `POST /api/challenges/members/{id}/next` for each member's next approved rule;
- Exercise Tracking for the positions, the counts, reliability, pause and resume;
- Score Management `POST /api/scoring/outcomes` for the finalized outcome.

## Rules

**Create (US-09)**
- **AC-09.1.** Solo has one confirmed member. Each member's next approved challenge is copied into `participant_rule_snapshots`.
- **AC-09.2.** A 1v1 keeps both member-to-position assignments and the ranked or practice selection. Both members need the same approved rule version (same exercise and level), so the comparison is fair.
- **AC-09.3.** The session keeps its copy. A later trainer approval or rule change does not alter its target, time or points.
- **AC-09.4.** The same member on both positions is refused (422) before anything is assigned.

**Run (US-10)**
- **AC-10.1.** Start is refused (409) while any assigned position is not tracked reliably.
- **AC-10.2.** One common active timer starts for both participants, and Exercise Tracking starts counting.
- **AC-10.3.** The attempt is a valid outcome when every target is reached or the common active limit expires. One finisher alone does not end the other participant's time. The time at which each participant first reached the target is kept for the `FIRST_TO_TARGET` rule.

**Pause and resume (US-11)**
- **AC-11.1.** When either position loses tracking, both counters and the common timer pause. `POST .../progress` does this when the tracking snapshot is not reliable.
- **AC-11.2.** The timer is stored as elapsed active milliseconds plus the instant it last started, so paused time never counts. Any replica can serve the next request.
- **AC-11.3.** Resume needs reliable tracking at every position and confirmed assignments. Reliable poses alone are refused (409).

**Close (US-12)**
- **AC-12.1.** A discomfort report from the participant or the trainer closes the attempt as `STOPPED`, with the reason and who reported it. Score Management gives a stopped outcome no points and no penalty.
- **AC-12.2.** A paused attempt whose tracking or identity cannot be resolved closes as `INCOMPLETE`. Score Management names no automatic winner.
- **AC-12.3.** `GET .../outcome` returns the members, counts, active time, interruption reason, validity and whether Scoring has confirmed it. A restart ends a live attempt as `INCOMPLETE` (`APPLICATION_RESTART`) and keeps the counts made before it. Compose runs one replica, so the service does this at start-up (`SESSION_RECOVER_ON_START=true`). Kubernetes runs two replicas, so there the kiosk calls `POST /api/session-recovery` after it restarts.

Every change locks the session row, so two kiosks or two replicas cannot move one session at the same time. When a step closes the session, the outcome is sent to Score Management after the commit. If Scoring does not confirm it, the outcome stays queued (`scored: false`) and is delivered at the next start-up or by `POST .../outcome/delivery`. Scoring ignores a repeat of the same outcome, so a retry never doubles points.

## API

| Method/path | Behavior |
| --- | --- |
| POST `/api/sessions` | Creates a solo or 1v1 session with the rule snapshot and assigns the tracking positions (201). |
| GET `/api/sessions/{id}` | State, rule, counts, active and remaining time, interruptions. |
| POST `/api/sessions/{id}/start` | Starts the common timer and counting; 409 if a position is not reliable. |
| POST `/api/sessions/{id}/progress` | Reads the counts; pauses on lost tracking; closes when all targets or the limit are reached. |
| POST `/api/sessions/{id}/pause` | Pauses both participants (`TRACKING_LOST` or `POSITION_SWAP_UNCERTAIN`). |
| POST `/api/sessions/{id}/resume` | Resumes when tracking is reliable and `assignments_confirmed` is true. |
| POST `/api/sessions/{id}/finish` | Closes a valid attempt; 409 before all targets or the limit. |
| POST `/api/sessions/{id}/discomfort` | Closes as `STOPPED` with the reason. |
| POST `/api/sessions/{id}/close` | Closes a paused attempt as `INCOMPLETE`. |
| GET `/api/sessions/{id}/outcome` | The outcome record and its scoring status; 409 while the session is open. |
| POST `/api/sessions/{id}/outcome/delivery` | Sends a queued outcome to Score Management again. |
| POST `/api/session-recovery` | Closes every live attempt after a kiosk restart. |

Metric: `gymarena_sessions_closed_total{status}`.

## Checks

- `tests/unit/test_session_service.py`: TC-SES-10 to TC-SES-24.
- `tests/smoke_sessions.py`: a real 1v1 on the Compose stack through Challenge, Exercise Tracking, Session and Score Management, then a discomfort stop, an unresolved close and a container restart.
