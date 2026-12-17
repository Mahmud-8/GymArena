"""SQL transactions connect only to the Notification database."""
from pathlib import Path
from uuid import uuid4

from psycopg.rows import dict_row

from domain.models import CHANNEL, JobStatus, MessageRecord, ReminderJob, ReminderSettings

JOB_COLUMNS = "job_id, member_id, expected_expiry, offset_days, due_at, status"
MESSAGE_COLUMNS = ("message_id, member_id, kind, recipient, body, selection_reason, status, job_id, "
                   "provider_message_id, created_at")
CURSOR = "membership-renewals"
# A claimed job whose worker stopped is claimable again after this lease.
LEASE = "interval '2 minutes'"


def _job(row) -> ReminderJob:
    return ReminderJob(row["job_id"], row["member_id"], row["expected_expiry"], row["offset_days"], row["due_at"],
                       JobStatus(row["status"]))


class SqlNotificationStore:
    def __init__(self, settings):
        self.settings_db = settings

    def migrate(self):
        migration = Path(__file__).resolve().parents[1] / "db/002_reminder_defaults.sql"
        with self.settings_db.connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(%s)", (1196573107,))
            connection.execute(migration.read_text(encoding="utf-8"))

    def settings(self):
        with self.settings_db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            head = cursor.execute("SELECT gym_timezone, send_time FROM reminder_settings WHERE settings_id = 1").fetchone()
            offsets = cursor.execute(
                "SELECT offset_days, offset_id FROM reminder_offsets WHERE settings_id = 1 AND enabled "
                "ORDER BY offset_days DESC").fetchall()
            return ReminderSettings(head["gym_timezone"], head["send_time"],
                                    {r["offset_days"]: r["offset_id"] for r in offsets})

    @staticmethod
    def _schedule(cursor, member_id, expiry, settings) -> int:
        created = 0
        for days, offset_id in settings.offsets.items():
            row = cursor.execute(
                "INSERT INTO reminder_jobs (job_id, member_id, offset_id, expected_expiry, offset_days, channel, due_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (member_id, expected_expiry, offset_days, channel) DO NOTHING RETURNING job_id",
                (uuid4(), member_id, offset_id, expiry, days, CHANNEL, settings.due_at(expiry, days))).fetchone()
            created += row is not None
        return created

    def schedule(self, member_id, expiry, settings):
        with self.settings_db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            self._schedule(cursor, member_id, expiry, settings)
        return self.jobs(member_id)

    def apply_renewal(self, event, settings):
        with self.settings_db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            # The cursor row lock serializes feed consumers; an event at or below it was applied.
            last = cursor.execute("SELECT last_sequence FROM renewal_cursors WHERE consumer_name = %s FOR UPDATE",
                                  (CURSOR,)).fetchone()["last_sequence"]
            if event.sequence <= last:
                return False, 0, 0
            cancelled = cursor.execute(
                "UPDATE reminder_jobs SET status = 'CANCELLED', version = version + 1 "
                "WHERE member_id = %s AND expected_expiry = %s AND status IN ('PENDING', 'CLAIMED') RETURNING job_id",
                (event.member_id, event.previous_expiry)).fetchall()
            scheduled = self._schedule(cursor, event.member_id, event.revised_expiry, settings)
            cursor.execute("UPDATE renewal_cursors SET last_sequence = %s WHERE consumer_name = %s",
                           (event.sequence, CURSOR))
            return True, len(cancelled), scheduled

    def cursor(self):
        with self.settings_db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            return cursor.execute("SELECT last_sequence FROM renewal_cursors WHERE consumer_name = %s",
                                  (CURSOR,)).fetchone()["last_sequence"]

    def claim_due(self, as_of, limit):
        with self.settings_db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute(
                "UPDATE reminder_jobs SET status = 'CLAIMED', lease_until = clock_timestamp() + " + LEASE + ", "
                "version = version + 1 WHERE job_id IN (SELECT job_id FROM reminder_jobs "
                "WHERE due_at <= %s AND (status = 'PENDING' OR (status = 'CLAIMED' AND lease_until < clock_timestamp())) "
                "ORDER BY due_at LIMIT %s FOR UPDATE SKIP LOCKED) RETURNING " + JOB_COLUMNS,
                (as_of, limit)).fetchall()
            return [_job(r) for r in rows]

    def finish(self, job_id, status):
        with self.settings_db.connect() as connection:
            connection.execute(
                "UPDATE reminder_jobs SET status = %s, lease_until = NULL, version = version + 1 "
                "WHERE job_id = %s AND status = 'CLAIMED'", (status.value, job_id))

    def record_reminder(self, job, message):
        with self.settings_db.connect() as connection, connection.cursor() as cursor:
            self._insert_message(cursor, message, f"reminder:{job.job_id}")
            cursor.execute(
                "UPDATE reminder_jobs SET status = %s, released_at = clock_timestamp(), lease_until = NULL, "
                "version = version + 1 WHERE job_id = %s",
                (JobStatus.ACCEPTED.value if message.status == "ACCEPTED" else JobStatus.FAILED.value, job.job_id))

    @staticmethod
    def _insert_message(cursor, message, dedupe_key):
        cursor.execute(
            "INSERT INTO message_records (message_id, job_id, member_id, kind, recipient, dedupe_key, body, "
            "selection_reason, provider_message_id, status) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (message.message_id, message.job_id, message.member_id, message.kind, message.recipient, dedupe_key,
             message.body, message.selection_reason, message.provider_message_id, message.status))
        cursor.execute(
            "INSERT INTO delivery_attempts (attempt_id, message_id, attempt_number, outcome, provider_message_id) "
            "VALUES (%s, %s, 1, %s, %s)",
            (uuid4(), message.message_id, message.status, message.provider_message_id))

    def jobs(self, member_id):
        with self.settings_db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute("SELECT " + JOB_COLUMNS + " FROM reminder_jobs WHERE member_id = %s "
                                  "ORDER BY expected_expiry, offset_days DESC", (member_id,)).fetchall()
            return [_job(r) for r in rows]

    def message_by_dedupe(self, dedupe_key):
        with self.settings_db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            row = cursor.execute("SELECT " + MESSAGE_COLUMNS + " FROM message_records WHERE dedupe_key = %s",
                                 (dedupe_key,)).fetchone()
            return MessageRecord(**row) if row else None

    def record_message(self, message, dedupe_key):
        with self.settings_db.connect() as connection, connection.cursor() as cursor:
            self._insert_message(cursor, message, dedupe_key)

    def messages(self, member_id):
        with self.settings_db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute("SELECT " + MESSAGE_COLUMNS + " FROM message_records WHERE member_id = %s "
                                  "ORDER BY created_at DESC, message_id LIMIT 50", (member_id,)).fetchall()
            return [MessageRecord(**r) for r in rows]
