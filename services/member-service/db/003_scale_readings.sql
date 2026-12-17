-- Additive migration for scale readings waiting for the member's confirmation (US-19, FR-10.2).
-- Confirmed readings are copied to weight_measurements in the same transaction; rejected ones are not.
CREATE TABLE IF NOT EXISTS scale_readings (
  reading_id UUID PRIMARY KEY,
  member_id UUID NOT NULL REFERENCES members(member_id) ON DELETE RESTRICT,
  weight_kg NUMERIC(7,3) NOT NULL CHECK (weight_kg BETWEEN 20 AND 300),
  read_at TIMESTAMPTZ NOT NULL,
  status TEXT NOT NULL DEFAULT 'PENDING_CONFIRMATION'
    CHECK (status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'DISCARDED')),
  decided_at TIMESTAMPTZ,
  CHECK ((status = 'PENDING_CONFIRMATION') = (decided_at IS NULL))
);
CREATE INDEX IF NOT EXISTS scale_readings_member ON scale_readings (member_id, read_at);
