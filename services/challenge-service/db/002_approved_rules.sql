-- GymArena challenge-service: trainer-approved rule versions for the prototype (US-27).
-- Target database: gymarena_challenge. Applied by the service at start-up; safe to repeat.
-- Levels 1 to 3 of both exercises, approved by the gym's head trainer on 1 December 2026.

INSERT INTO "challenge_rule_versions" ("rule_version_id", "exercise", "level", "target_repetitions", "active_limit_ms",
  "reward_points", "timeout_deduction", "winner_rule", "approved_by", "approved_at") VALUES
  ('c4a11e00-0001-4000-8000-000000000001', 'SQUAT', 1, 10, 60000, 10, 2, 'FIRST_TO_TARGET', '7a1e0000-0000-4000-8000-0000000000a1', '2026-12-01 09:00:00+02'),
  ('c4a11e00-0001-4000-8000-000000000002', 'SQUAT', 2, 15, 60000, 15, 3, 'FIRST_TO_TARGET', '7a1e0000-0000-4000-8000-0000000000a1', '2026-12-01 09:00:00+02'),
  ('c4a11e00-0001-4000-8000-000000000003', 'SQUAT', 3, 20, 60000, 20, 4, 'FIRST_TO_TARGET', '7a1e0000-0000-4000-8000-0000000000a1', '2026-12-01 09:00:00+02'),
  ('c4a11e00-0002-4000-8000-000000000001', 'JUMPING_JACK', 1, 15, 45000, 10, 2, 'FIRST_TO_TARGET', '7a1e0000-0000-4000-8000-0000000000a1', '2026-12-01 09:00:00+02'),
  ('c4a11e00-0002-4000-8000-000000000002', 'JUMPING_JACK', 2, 25, 45000, 15, 3, 'FIRST_TO_TARGET', '7a1e0000-0000-4000-8000-0000000000a1', '2026-12-01 09:00:00+02'),
  ('c4a11e00-0002-4000-8000-000000000003', 'JUMPING_JACK', 3, 35, 45000, 20, 4, 'FIRST_TO_TARGET', '7a1e0000-0000-4000-8000-0000000000a1', '2026-12-01 09:00:00+02')
ON CONFLICT ("rule_version_id") DO NOTHING;
