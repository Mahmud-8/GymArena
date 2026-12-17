"""SQL transactions connect only to the Scoring database."""
import hashlib
from uuid import uuid4

from psycopg.rows import dict_row

from domain.models import ApprovedSummary, HistoryEntry, OutcomeConflict, Receipt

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
