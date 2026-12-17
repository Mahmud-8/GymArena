-- GymArena exercise-tracking-service: counting state per session position (US-02, US-04).
-- Target database: gymarena_tracking. Applied by the service at start-up; safe to repeat.

CREATE TABLE IF NOT EXISTS "tracking_streams" (
  "session_id" UUID NOT NULL,
  "position" SMALLINT NOT NULL,
  "member_id" UUID NOT NULL,
  "exercise" TEXT NOT NULL,
  "counter_state" TEXT NOT NULL DEFAULT 'WAITING_FOR_START',
  "accepted_count" INTEGER NOT NULL DEFAULT 0,
  "active" BOOLEAN NOT NULL DEFAULT FALSE,
  "reliable" BOOLEAN NOT NULL DEFAULT TRUE,
  "cycle_min_angle" NUMERIC(6,2),
  "last_cue" TEXT,
  "updated_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY ("session_id", "position"),
  UNIQUE ("session_id", "member_id"),
  CHECK (position IN (1,2)),
  CHECK (exercise IN ('SQUAT', 'JUMPING_JACK')),
  CHECK (counter_state IN ('WAITING_FOR_START', 'CYCLE_STARTED', 'END_REACHED')),
  CHECK (accepted_count >= 0)
);

COMMENT ON COLUMN "tracking_streams"."session_id" IS 'External identity reference: session-service.sessions.session_id; resolve through the owning service API, never by direct database access.';
COMMENT ON COLUMN "tracking_streams"."member_id" IS 'External identity reference: member-service.members.member_id; resolve through the owning service API, never by direct database access.';

-- One row per accepted repetition event; the sequence equals the participant count after it.
CREATE TABLE IF NOT EXISTS "accepted_repetitions" (
  "session_id" UUID NOT NULL,
  "position" SMALLINT NOT NULL,
  "sequence" INTEGER NOT NULL,
  "member_id" UUID NOT NULL,
  "accepted_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY ("session_id", "position", "sequence"),
  CHECK (sequence > 0),
  FOREIGN KEY ("session_id", "position") REFERENCES "tracking_streams" ("session_id", "position") ON DELETE RESTRICT
);

-- Version 1 of both exercises, with the same thresholds as the Java domain cycles.
INSERT INTO "exercise_configs" ("config_id", "exercise", "version", "min_visibility", "min_cycle_ms") VALUES
  ('5d1c0f6e-0001-4000-8000-000000000001', 'SQUAT', 1, 0.600, 0),
  ('5d1c0f6e-0002-4000-8000-000000000002', 'JUMPING_JACK', 1, 0.600, 0)
ON CONFLICT ("exercise", "version") DO NOTHING;

INSERT INTO "phase_rules" ("phase_rule_id", "config_id", "phase", "feature_name", "comparison", "threshold") VALUES
  ('5d1c0f6e-0101-4000-8000-000000000101', '5d1c0f6e-0001-4000-8000-000000000001', 0, 'knee_angle', 'GE', 160),
  ('5d1c0f6e-0102-4000-8000-000000000102', '5d1c0f6e-0001-4000-8000-000000000001', 1, 'knee_angle', 'LE', 90),
  ('5d1c0f6e-0201-4000-8000-000000000201', '5d1c0f6e-0002-4000-8000-000000000002', 0, 'arms_up', 'LE', 0),
  ('5d1c0f6e-0202-4000-8000-000000000202', '5d1c0f6e-0002-4000-8000-000000000002', 0, 'feet_apart', 'LE', 0),
  ('5d1c0f6e-0203-4000-8000-000000000203', '5d1c0f6e-0002-4000-8000-000000000002', 1, 'arms_up', 'GE', 1),
  ('5d1c0f6e-0204-4000-8000-000000000204', '5d1c0f6e-0002-4000-8000-000000000002', 1, 'feet_apart', 'GE', 1)
ON CONFLICT ("config_id", "phase", "feature_name") DO NOTHING;
