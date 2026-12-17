# Score Management

Owner: Mohamed Hegazy ([@mohamed-hegazy1](https://github.com/mohamed-hegazy1))

Interface: `IScoring`

Requirements: FR-15, FR-16 (story US-30/GYM-43)

Applies each finalized outcome once, decides 1v1 winners by the fixed winner rule, gives no automatic winner to an unfinished competition, and reports approved activity to the other services.

- Entry point: `api/routes.py`. Layers: `domain/` (rules), `application/` (use cases), `infrastructure/` (PostgreSQL).
- Schema: `db/001_initial.sql` (scores, processed sessions, score entries, leaderboard outbox and views).
- Score console: http://localhost:8108/console/
- API reference: http://localhost:8108/docs
- See [challenges and scoring](../../docs/challenges-and-scoring.md) for the rules, the API and the checks.
