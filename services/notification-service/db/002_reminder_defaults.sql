-- GymArena notification-service: default reminder policy (US-13, US-14).
-- Target database: gymarena_notification. Applied by the service at start-up; safe to repeat.
-- Reminders go out at 10:00 gym time, 7, 3 and 1 days before the expiry date.

INSERT INTO "reminder_settings" ("settings_id", "gym_timezone", "send_time") VALUES (1, 'Africa/Cairo', '10:00')
ON CONFLICT ("settings_id") DO NOTHING;

INSERT INTO "reminder_offsets" ("offset_id", "settings_id", "offset_days") VALUES
  ('7e1a0c55-0007-4000-8000-000000000007', 1, 7),
  ('7e1a0c55-0003-4000-8000-000000000003', 1, 3),
  ('7e1a0c55-0001-4000-8000-000000000001', 1, 1)
ON CONFLICT ("settings_id", "offset_days") DO NOTHING;
