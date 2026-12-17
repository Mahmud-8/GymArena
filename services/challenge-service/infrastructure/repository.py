"""SQL transactions connect only to the Challenge database."""
from pathlib import Path
from uuid import uuid4

from psycopg.rows import dict_row

from domain.models import Adaptation, Assignment, LevelApproval, RuleVersion

RULE_COLUMNS = ("r.rule_version_id, r.exercise, r.level, r.target_repetitions, r.active_limit_ms, r.reward_points, "
                "r.timeout_deduction, r.winner_rule")


def _rule(row) -> RuleVersion:
    return RuleVersion(*(row[k] for k in ("rule_version_id", "exercise", "level", "target_repetitions",
                                          "active_limit_ms", "reward_points", "timeout_deduction", "winner_rule")))


class SqlChallengeStore:
    def __init__(self, settings):
        self.settings = settings

    def migrate(self):
        migration = Path(__file__).resolve().parents[1] / "db/002_approved_rules.sql"
        with self.settings.connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(%s)", (1196573113,))
            connection.execute(migration.read_text(encoding="utf-8"))

    def approved_rules(self, exercise):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            # The newest approved version of each level is the one in force.
            rows = cursor.execute(
                "SELECT DISTINCT ON (r.level) " + RULE_COLUMNS + " FROM challenge_rule_versions r "
                "WHERE r.exercise = %s AND r.approved_at IS NOT NULL ORDER BY r.level, r.approved_at DESC",
                (exercise,)).fetchall()
            return {r["level"]: _rule(r) for r in rows}

    def record_assessment(self, member_id, exercise, observed_repetitions, active_ms, trainer_id, approved_level):
        assessment_id, approval_id = uuid4(), uuid4()
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                "INSERT INTO assessments (assessment_id, member_id, exercise, observed_repetitions, active_ms, trainer_id) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (assessment_id, member_id, exercise, observed_repetitions, active_ms, trainer_id))
            row = cursor.execute(
                "INSERT INTO level_approvals (approval_id, assessment_id, member_id, exercise, approved_level, trainer_id) "
                "VALUES (%s, %s, %s, %s, %s, %s) RETURNING approved_at",
                (approval_id, assessment_id, member_id, exercise, approved_level, trainer_id)).fetchone()
            cursor.execute(
                "INSERT INTO current_levels (member_id, exercise, approval_id) VALUES (%s, %s, %s) "
                "ON CONFLICT (member_id, exercise) DO UPDATE SET approval_id = EXCLUDED.approval_id",
                (member_id, exercise, approval_id))
            return LevelApproval(approval_id, member_id, exercise, approved_level, row["approved_at"])

    def current_approval(self, member_id, exercise):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            row = cursor.execute(
                "SELECT a.approval_id, a.member_id, a.exercise, a.approved_level, a.approved_at FROM current_levels c "
                "JOIN level_approvals a ON a.approval_id = c.approval_id WHERE c.member_id = %s AND c.exercise = %s",
                (member_id, exercise)).fetchone()
            return LevelApproval(**row) if row else None

    def last_assignment(self, member_id, exercise):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            row = cursor.execute(
                "SELECT s.assignment_id, s.member_id, s.basis_approval_id, s.assigned_at, " + RULE_COLUMNS + " "
                "FROM challenge_assignments s JOIN challenge_rule_versions r ON r.rule_version_id = s.rule_version_id "
                "WHERE s.member_id = %s AND s.exercise = %s ORDER BY s.assigned_at DESC, s.assignment_id LIMIT 1",
                (member_id, exercise)).fetchone()
            if row is None:
                return None
            rule = _rule(row)
            return Assignment(row["assignment_id"], row["member_id"], rule, row["basis_approval_id"],
                              Adaptation(rule.level, "NONE", "Previous assignment."), row["assigned_at"])

    def save_assignment(self, assignment):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            row = cursor.execute(
                "INSERT INTO challenge_assignments (assignment_id, member_id, exercise, rule_version_id, basis_approval_id, "
                "assigned_at) VALUES (%s, %s, %s, %s, %s, clock_timestamp()) RETURNING assigned_at",
                (assignment.assignment_id, assignment.member_id, assignment.rule.exercise, assignment.rule.rule_version_id,
                 assignment.basis_approval_id)).fetchone()
            return Assignment(assignment.assignment_id, assignment.member_id, assignment.rule,
                              assignment.basis_approval_id, assignment.adaptation, row["assigned_at"])
