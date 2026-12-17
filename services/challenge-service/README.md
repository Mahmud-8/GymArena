# Challenge Management

Owner: Mohamed Hegazy ([@mohamed-hegazy1](https://github.com/mohamed-hegazy1))

Interface: `IChallenge`

Requirements: FR-13, FR-14 (story US-27/GYM-33)

Records supervised assessments and trainer-approved levels, assigns only trainer-approved rule versions, and adapts the target within one level of the approved level, based only on valid completed results.

- Entry point: `api/routes.py`. Layers: `domain/` (rules), `application/` (use cases), `infrastructure/` (PostgreSQL and the Score Management history reader).
- Schema: `db/001_initial.sql`, plus `db/002_approved_rules.sql`, which seeds the trainer-approved rules for levels 1 to 3 of both exercises.
- Challenge desk: http://localhost:8107/console/
- API reference: http://localhost:8107/docs
- See [challenges and scoring](../../docs/challenges-and-scoring.md) for the rules, the API and the checks.
