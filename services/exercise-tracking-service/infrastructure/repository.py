"""SQL transactions connect only to the Exercise Tracking database."""
import hashlib
from pathlib import Path
from uuid import UUID, uuid4

from psycopg.rows import dict_row

from application.tracking import Change, SessionSnapshot
from domain.models import CounterState, ExerciseConfig, Phase, PhaseRule, TrackingStream

STREAM_COLUMNS = ("session_id, position, member_id, exercise, counter_state, accepted_count, "
                  "active, reliable, cycle_min_angle, last_cue")


def _stream(row) -> TrackingStream:
    angle = row["cycle_min_angle"]
    return TrackingStream(
        row["session_id"], row["position"], row["member_id"], row["exercise"],
        CounterState(row["counter_state"]), row["accepted_count"], row["active"], row["reliable"],
        float(angle) if angle is not None else None, row["last_cue"])


def _lock_key(session_id: UUID) -> int:
    return int.from_bytes(hashlib.sha256(b"tracking:" + session_id.bytes).digest()[:8], "big", signed=True)


class SqlTrackingStore:
    def __init__(self, settings):
        self.settings = settings

    def migrate(self):
        migration = Path(__file__).resolve().parents[1] / "db/002_tracking_streams.sql"
        with self.settings.connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(%s)", (1196573101,))
            connection.execute(migration.read_text(encoding="utf-8"))

    def change(self, session_id, decide):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            # One session at a time: frames of both positions and pause/resume are serialized,
            # also when the service runs as several replicas.
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", (_lock_key(session_id),))
            rows = cursor.execute(
                "SELECT " + STREAM_COLUMNS + " FROM tracking_streams WHERE session_id = %s ORDER BY position",
                (session_id,)).fetchall()
            change = Change({row["position"]: _stream(row) for row in rows})
            result = decide(change)
            for stream in change.saved.values():
                cursor.execute(
                    "INSERT INTO tracking_streams (" + STREAM_COLUMNS + ") VALUES "
                    "(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (session_id, position) DO UPDATE SET counter_state = EXCLUDED.counter_state, "
                    "accepted_count = EXCLUDED.accepted_count, active = EXCLUDED.active, "
                    "reliable = EXCLUDED.reliable, cycle_min_angle = EXCLUDED.cycle_min_angle, "
                    "last_cue = EXCLUDED.last_cue, updated_at = clock_timestamp()",
                    (stream.session_id, stream.position, stream.member_id, stream.exercise,
                     stream.counter_state.value, stream.accepted_count, stream.active, stream.reliable,
                     stream.cycle_min_angle, stream.last_cue))
            for stream in change.repetitions:
                cursor.execute(
                    "INSERT INTO accepted_repetitions (session_id, position, sequence, member_id) "
                    "VALUES (%s, %s, %s, %s)",
                    (stream.session_id, stream.position, stream.accepted_count, stream.member_id))
            for position, event in change.events:
                member = change.streams[position].member_id if position is not None else None
                cursor.execute(
                    "INSERT INTO tracking_diagnostics "
                    "(diagnostic_id, session_id, member_id, reason_code, position, observed_at) "
                    "VALUES (%s, %s, %s, %s, %s, clock_timestamp())",
                    (uuid4(), session_id, member, event.value, position))
            return result

    def config(self, exercise):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            head = cursor.execute(
                "SELECT config_id, version, min_visibility FROM exercise_configs WHERE exercise = %s "
                "ORDER BY version DESC LIMIT 1", (exercise,)).fetchone()
            if head is None:
                return None
            rules = cursor.execute(
                "SELECT phase, feature_name, comparison, threshold FROM phase_rules WHERE config_id = %s "
                "ORDER BY phase, feature_name", (head["config_id"],)).fetchall()
            return ExerciseConfig(exercise, head["version"], float(head["min_visibility"]), tuple(
                PhaseRule(Phase.START if r["phase"] == 0 else Phase.END, r["feature_name"], r["comparison"],
                          float(r["threshold"])) for r in rules))

    def snapshot(self, session_id, limit):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute(
                "SELECT " + STREAM_COLUMNS + " FROM tracking_streams WHERE session_id = %s ORDER BY position",
                (session_id,)).fetchall()
            diagnostics = cursor.execute(
                "SELECT reason_code, position, observed_at FROM tracking_diagnostics WHERE session_id = %s "
                "ORDER BY observed_at DESC, diagnostic_id LIMIT %s", (session_id, limit)).fetchall()
            return SessionSnapshot(session_id, [_stream(r) for r in rows], diagnostics)
