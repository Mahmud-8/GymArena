"""SQL transactions connect only to the Session database."""
from pathlib import Path

from psycopg.rows import dict_row

from domain.models import FINAL, Interruption, Participant, RuleSnapshot, Session, UnknownSession, fingerprint

SESSION_COLUMNS = ("session_id, mode, ranked, exercise, status, active_limit_ms, active_elapsed_ms, active_started_at, "
                   "winner_rule, version, created_at, ended_at, time_limit_reached, stop_reported_by")


class SqlSessionStore:
    def __init__(self, settings):
        self.settings = settings

    def migrate(self):
        migration = Path(__file__).resolve().parents[1] / "db/002_session_lifecycle.sql"
        with self.settings.connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(%s)", (1196573103,))
            connection.execute(migration.read_text(encoding="utf-8"))

    def create(self, session: Session) -> Session:
        rule = session.rule
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                "INSERT INTO sessions (session_id, mode, ranked, exercise, status, active_limit_ms, winner_rule) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (session.session_id, session.mode, session.ranked, rule.exercise, session.status,
                 rule.active_limit_ms, rule.winner_rule))
            for p in session.participants:
                cursor.execute(
                    "INSERT INTO session_participants (session_id, member_id, position, display_name) VALUES (%s, %s, %s, %s)",
                    (session.session_id, p.member_id, p.position, p.display_name))
                # AC-09.3: a copy of the approved rule; later trainer edits never reach this row.
                cursor.execute(
                    "INSERT INTO participant_rule_snapshots (session_id, member_id, source_assignment_id, source_rule_version, "
                    "challenge_level, target_repetitions, reward_points, timeout_deduction) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (session.session_id, p.member_id, p.assignment_id, rule.rule_version_id, rule.level,
                     rule.target_repetitions, rule.reward_points, rule.timeout_deduction))
            return self._load(cursor, session.session_id, lock=False)

    def change(self, session_id, decide) -> Session:
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            session = self._load(cursor, session_id, lock=True)
            decide(session)
            self._save(cursor, session)
            return session

    def get(self, session_id):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            try:
                return self._load(cursor, session_id, lock=False)
            except UnknownSession:
                return None

    def live_ids(self):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute("SELECT session_id FROM sessions WHERE status IN ('ACTIVE', 'PAUSED') "
                                  "ORDER BY created_at").fetchall()
            return [r["session_id"] for r in rows]

    def unscored(self):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute("SELECT session_id FROM session_outcomes WHERE scored_at IS NULL "
                                  "ORDER BY finalized_at LIMIT 50").fetchall()
            return [r["session_id"] for r in rows]

    def score_state(self, session_id):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            row = cursor.execute("SELECT scored_at, score_result FROM session_outcomes WHERE session_id = %s",
                                 (session_id,)).fetchone()
            return {"scored": row["scored_at"] is not None, "score_result": row["score_result"]} if row else None

    def mark_scored(self, session_id, result):
        with self.settings.connect() as connection:
            connection.execute("UPDATE session_outcomes SET scored_at = COALESCE(scored_at, clock_timestamp()), "
                               "score_result = %s WHERE session_id = %s", (result, session_id))

    def _load(self, cursor, session_id, lock) -> Session:
        row = cursor.execute("SELECT " + SESSION_COLUMNS + " FROM sessions WHERE session_id = %s"
                             + (" FOR UPDATE" if lock else ""), (session_id,)).fetchone()
        if row is None:
            raise UnknownSession
        people = cursor.execute(
            "SELECT p.member_id, p.position, p.display_name, p.accepted_count, p.target_reached_after_ms, "
            "r.source_assignment_id, r.source_rule_version, r.challenge_level, r.target_repetitions, r.reward_points, "
            "r.timeout_deduction FROM session_participants p JOIN participant_rule_snapshots r "
            "ON r.session_id = p.session_id AND r.member_id = p.member_id WHERE p.session_id = %s ORDER BY p.position",
            (session_id,)).fetchall()
        first = people[0]
        rule = RuleSnapshot(first["source_rule_version"], row["exercise"], first["challenge_level"],
                            first["target_repetitions"], row["active_limit_ms"], first["reward_points"],
                            first["timeout_deduction"], row["winner_rule"])
        stops = cursor.execute(
            "SELECT interruption_id, reason, affected_member_id, started_at, resolved_at FROM session_interruptions "
            "WHERE session_id = %s ORDER BY started_at, interruption_id", (session_id,)).fetchall()
        return Session(
            row["session_id"], row["mode"], row["ranked"], rule,
            [Participant(p["member_id"], p["display_name"], p["position"], p["source_assignment_id"],
                         p["accepted_count"], p["target_reached_after_ms"]) for p in people],
            row["status"], row["active_elapsed_ms"], row["active_started_at"], row["created_at"], row["ended_at"],
            row["time_limit_reached"], row["stop_reported_by"],
            [Interruption(s["interruption_id"], s["reason"], s["affected_member_id"], s["started_at"], s["resolved_at"])
             for s in stops], row["version"])

    def _save(self, cursor, session: Session):
        cursor.execute(
            "UPDATE sessions SET status = %s, active_elapsed_ms = %s, active_started_at = %s, ended_at = %s, "
            "time_limit_reached = %s, stop_reported_by = %s, version = version + 1 WHERE session_id = %s",
            (session.status, session.active_elapsed_ms, session.active_started_at, session.ended_at,
             session.time_limit_reached, session.stop_reported_by, session.session_id))
        session.version += 1
        for p in session.participants:
            cursor.execute(
                "UPDATE session_participants SET accepted_count = %s, target_completed = %s, target_reached_after_ms = %s "
                "WHERE session_id = %s AND member_id = %s",
                (p.accepted_count, p.reached_after_ms is not None, p.reached_after_ms, session.session_id, p.member_id))
        for i in session.interruptions:
            cursor.execute(
                "INSERT INTO session_interruptions (interruption_id, session_id, affected_member_id, reason, started_at, "
                "resolved_at) VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (interruption_id) DO UPDATE SET resolved_at = EXCLUDED.resolved_at",
                (i.interruption_id, session.session_id, i.member_id, i.reason, i.started_at, i.resolved_at))
        if session.status in FINAL:
            cursor.execute(
                "INSERT INTO session_outcomes (session_id, final_status, outcome_version, outcome_fingerprint, "
                "active_elapsed_ms) VALUES (%s, %s, 1, %s, %s) ON CONFLICT (session_id) DO NOTHING",
                (session.session_id, session.status, fingerprint(session.outcome()), session.active_elapsed_ms))
