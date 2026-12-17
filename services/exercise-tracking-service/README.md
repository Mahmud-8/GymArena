# Exercise Tracking Management

Owner: Mahmoud Emad ([@Mahmud-8](https://github.com/Mahmud-8))

Interface: `IExerciseTracking`

Requirements: FR-01, FR-02 (stories US-02/GYM-38 and US-04/GYM-37)

Counts accepted squats and jumping jacks for each session position, shows movement cues when the pose evidence is clear, reports tracking reliability, and discards partial repetitions on pause.

- Entry point: `api/routes.py`. Layers: `domain/` (rules), `application/` (use cases), `infrastructure/` (PostgreSQL).
- Schema: `db/001_initial.sql`, plus `db/002_tracking_streams.sql`, which the service applies at start-up.
- Session display: http://localhost:8101/display/
- API reference: http://localhost:8101/docs
- See [exercise tracking](../../docs/exercise-tracking.md) for the rules, the API and the checks.
