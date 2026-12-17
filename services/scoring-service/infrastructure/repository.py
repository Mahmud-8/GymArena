"""SQL transactions connect only to the Scoring database."""
import hashlib
from uuid import uuid4

from psycopg.rows import dict_row

from domain.models import ApprovedSummary, HistoryEntry, OutcomeConflict, Participation, Receipt, Total

RECEIPT = ("SELECT p.session_id, p.outcome_status, p.ranked, p.winner_member_id, p.is_tie, "
           "e.member_id, e.delta FROM processed_sessions p JOIN score_entries e ON e.session_id = p.session_id "
           "WHERE p.session_id = %s ORDER BY e.member_id")


def reason(outcome, participant, delta) -> str:
    if not outcome.valid:
        return "NO_POINTS_" + outcome.status
    if participant.reached_target:
        return "TARGET_REACHED"
    return "TIMEOUT_DEDUCTION" if delta < 0 else "NO_POINTS"


def _receipt(rows) -> Receipt | None:
    if not rows:
        return None
    head = rows[0]
    if head["outcome_status"] != "VALID_COMPLETED":
        result = "NO_AUTOMATIC_WINNER"
    elif len(rows) == 1:
        result = "SOLO"
    else:
        result = "TIE" if head["is_tie"] else "WINNER"
    return Receipt(head["session_id"], head["outcome_status"], result, head["winner_member_id"],
                   {r["member_id"]: r["delta"] for r in rows}, head["ranked"])


class SqlScoringStore:
    def __init__(self, settings):
        self.settings = settings

    def apply(self, outcome, receipt, fingerprint):
        lock = int.from_bytes(hashlib.sha256(outcome.session_id.bytes).digest()[:8], "big", signed=True)
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", (lock,))
            known = cursor.execute("SELECT outcome_fingerprint FROM processed_sessions WHERE session_id = %s",
                                   (outcome.session_id,)).fetchone()
            if known:
                if known["outcome_fingerprint"] != fingerprint:
                    raise OutcomeConflict
                return _receipt(cursor.execute(RECEIPT, (outcome.session_id,)).fetchall()), False
            for p in outcome.participants:
                cursor.execute("INSERT INTO member_scores (member_id, display_name) VALUES (%s, %s) "
                               "ON CONFLICT (member_id) DO NOTHING", (p.member_id, p.display_name))
            cursor.execute(
                "INSERT INTO processed_sessions (session_id, outcome_fingerprint, outcome_status, ranked, "
                "winner_member_id, is_tie) VALUES (%s, %s, %s, %s, %s, %s)",
                (outcome.session_id, fingerprint, outcome.status, outcome.ranked, receipt.winner_member_id,
                 receipt.result == "TIE"))
            eligible = outcome.ranked and outcome.valid
            for p in outcome.participants:
                delta = receipt.points[p.member_id]
                cursor.execute(
                    "INSERT INTO score_entries (entry_id, session_id, member_id, delta, reason, leaderboard_eligible, "
                    "rule_version_id, exercise, challenge_level) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (uuid4(), outcome.session_id, p.member_id, delta, reason(outcome, p, delta), eligible,
                     outcome.rule_version_id, outcome.exercise, outcome.challenge_level))
                cursor.execute(
                    "UPDATE member_scores SET points_balance = points_balance + %s, "
                    "leaderboard_points = leaderboard_points + %s, updated_at = clock_timestamp() WHERE member_id = %s",
                    (delta, delta if eligible else 0, p.member_id))
            if eligible:
                version = cursor.execute("UPDATE leaderboard_state SET version = version + 1 WHERE state_id = 1 "
                                         "RETURNING version").fetchone()["version"]
                event_id = uuid4()
                cursor.execute("INSERT INTO leaderboard_outbox (event_id, version, event_type, session_id) "
                               "VALUES (%s, %s, 'POINTS_UPDATED', %s)", (event_id, version, outcome.session_id))
                for p in outcome.participants:
                    cursor.execute("INSERT INTO leaderboard_outbox_members (event_id, member_id) VALUES (%s, %s)",
                                   (event_id, p.member_id))
            return receipt, True

    def receipt(self, session_id):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            return _receipt(cursor.execute(RECEIPT, (session_id,)).fetchall())

    def summary(self, member_id):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            totals = cursor.execute(
                "SELECT COUNT(*) AS sessions, COALESCE(SUM(e.delta), 0) AS points, "
                "COUNT(*) FILTER (WHERE p.winner_member_id = e.member_id) AS wins "
                "FROM score_entries e JOIN processed_sessions p ON p.session_id = e.session_id "
                "WHERE e.member_id = %s AND p.outcome_status = 'VALID_COMPLETED'", (member_id,)).fetchone()
            if not totals["sessions"]:
                return None
            last = cursor.execute(
                "SELECT e.session_id, e.created_at FROM score_entries e JOIN processed_sessions p "
                "ON p.session_id = e.session_id WHERE e.member_id = %s AND p.outcome_status = 'VALID_COMPLETED' "
                "ORDER BY e.created_at DESC, e.session_id LIMIT 1", (member_id,)).fetchone()
            return ApprovedSummary(totals["sessions"], int(totals["points"]), totals["wins"], last["session_id"],
                                   last["created_at"])

    def history(self, member_id, exercise, limit):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute(
                "SELECT e.session_id, p.outcome_status AS status, e.exercise, e.challenge_level, "
                "(e.reason = 'TARGET_REACHED') AS reached_target, e.delta, e.created_at "
                "FROM score_entries e JOIN processed_sessions p ON p.session_id = e.session_id "
                "WHERE e.member_id = %s AND e.exercise = %s ORDER BY e.created_at DESC, e.session_id LIMIT %s",
                (member_id, exercise, limit)).fetchall()
            return [HistoryEntry(**r) for r in rows]

    def leaderboard(self, limit):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            return cursor.execute("SELECT member_id, display_name, leaderboard_points, position "
                                  "FROM overall_leaderboard ORDER BY position, display_name LIMIT %s", (limit,)).fetchall()

    # --- US-32 ----------------------------------------------------------------------------------
    def comparable_totals(self, exercise, level):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute(
                "SELECT e.member_id, m.display_name, SUM(e.delta) AS points FROM score_entries e "
                "JOIN member_scores m ON m.member_id = e.member_id "
                "WHERE e.leaderboard_eligible AND e.exercise = %s AND e.challenge_level = %s "
                "GROUP BY e.member_id, m.display_name", (exercise, level)).fetchall()
            return [Total(r["member_id"], r["display_name"], int(r["points"])) for r in rows]

    def board(self):
        # One statement, so the version and the rows come from the same committed snapshot (AC-32.10).
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute(
                "SELECT s.version, m.member_id, m.display_name, m.leaderboard_points FROM leaderboard_state s "
                "LEFT JOIN member_scores m ON TRUE WHERE s.state_id = 1").fetchall()
            return rows[0]["version"], [Total(r["member_id"], r["display_name"], int(r["leaderboard_points"]))
                                        for r in rows if r["member_id"] is not None]

    def participation(self):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute(
                "SELECT m.member_id, m.display_name, COUNT(e.entry_id) AS approved_attempts, "
                "COALESCE(SUM(e.delta), 0) AS points FROM member_scores m "
                "LEFT JOIN score_entries e ON e.member_id = m.member_id AND e.leaderboard_eligible "
                "GROUP BY m.member_id, m.display_name ORDER BY m.display_name, m.member_id").fetchall()
            return [Participation(r["member_id"], r["display_name"], r["approved_attempts"], int(r["points"]))
                    for r in rows]

    def registration_cursor(self):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            return cursor.execute("SELECT last_sequence FROM registration_cursors "
                                  "WHERE consumer_name = 'member-registration'").fetchone()["last_sequence"]

    def add_registrations(self, events, next_cursor):
        """One zero-point board entry and one MEMBER_REGISTERED board event per new member (AC-32.4)."""
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            last = cursor.execute("SELECT last_sequence FROM registration_cursors "
                                  "WHERE consumer_name = 'member-registration' FOR UPDATE").fetchone()["last_sequence"]
            added = 0
            for event in events:
                if event["sequence"] <= last:
                    continue                    # another replica or an earlier sync already took it
                inserted = cursor.execute(
                    "INSERT INTO member_scores (member_id, display_name, registration_event_id) VALUES (%s, %s, %s) "
                    "ON CONFLICT DO NOTHING RETURNING member_id",
                    (event["member_id"], event["display_name"], event["event_id"])).fetchone()
                if inserted is None:
                    continue                    # already on the board from an earlier scored outcome
                version = cursor.execute("UPDATE leaderboard_state SET version = version + 1 WHERE state_id = 1 "
                                         "RETURNING version").fetchone()["version"]
                event_id = uuid4()
                cursor.execute("INSERT INTO leaderboard_outbox (event_id, version, event_type) "
                               "VALUES (%s, %s, 'MEMBER_REGISTERED')", (event_id, version))
                cursor.execute("INSERT INTO leaderboard_outbox_members (event_id, member_id) VALUES (%s, %s)",
                               (event_id, event["member_id"]))
                added += 1
            cursor.execute("UPDATE registration_cursors SET last_sequence = GREATEST(last_sequence, %s) "
                           "WHERE consumer_name = 'member-registration'", (next_cursor,))
            return added
