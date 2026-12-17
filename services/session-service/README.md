# Session Management

Owner: Ahmed Ebrahim ([@AhmedEbrahem25](https://github.com/AhmedEbrahem25))

Interface: `ISessionControl`

Requirements: FR-05, FR-06 (stories US-09/GYM-34, US-10/GYM-39, US-11/GYM-40, US-12/GYM-41)

Creates solo and local 1v1 attempts with a fixed copy of each member's approved rule, runs one common active timer, pauses both participants together when tracking is lost, resumes only after the assignments are confirmed, and closes every attempt with an explicit status. The finalized outcome goes to Score Management once.

- Entry point: `api/routes.py`. Layers: `domain/` (the session state machine), `application/` (use cases), `infrastructure/` (PostgreSQL and the Challenge, Exercise Tracking and Score Management clients).
- Schema: `db/001_initial.sql`, plus `db/002_session_lifecycle.sql`, which the service applies at start-up.
- Session desk: http://localhost:8103/console/ (send pose frames from http://localhost:8101/display/?session=ID)
- API reference: http://localhost:8103/docs
- See [sessions](../../docs/sessions.md) for the rules, the API and the checks.
