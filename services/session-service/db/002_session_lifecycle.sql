-- GymArena session-service: the columns the session lifecycle slice needs (US-09 to US-12).
-- Target database: gymarena_session. Applied by the service at start-up; safe to repeat.

ALTER TABLE "session_participants" ADD COLUMN IF NOT EXISTS "display_name" TEXT NOT NULL DEFAULT '';
-- Active milliseconds at which the participant first reached the target (FIRST_TO_TARGET rule).
ALTER TABLE "session_participants" ADD COLUMN IF NOT EXISTS "target_reached_after_ms" BIGINT;

-- True when the common active limit, not every target, ended a valid attempt.
ALTER TABLE "sessions" ADD COLUMN IF NOT EXISTS "time_limit_reached" BOOLEAN NOT NULL DEFAULT FALSE;
-- PARTICIPANT or TRAINER for a discomfort stop (AC-12.1).
ALTER TABLE "sessions" ADD COLUMN IF NOT EXISTS "stop_reported_by" TEXT;

-- Set once Score Management has confirmed the finalized outcome; NULL means it is still queued.
ALTER TABLE "session_outcomes" ADD COLUMN IF NOT EXISTS "scored_at" TIMESTAMPTZ;
ALTER TABLE "session_outcomes" ADD COLUMN IF NOT EXISTS "score_result" TEXT;

CREATE INDEX IF NOT EXISTS "live_sessions" ON "sessions" ("status") WHERE status IN ('ACTIVE', 'PAUSED');
CREATE INDEX IF NOT EXISTS "unscored_outcomes" ON "session_outcomes" ("finalized_at") WHERE scored_at IS NULL;
