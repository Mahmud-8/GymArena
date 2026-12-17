"""SQL transactions connect only to the Face Recognition database."""
from uuid import uuid4

from psycopg.rows import dict_row

from domain.models import Enrollment, StoredReference

MODEL_TAG = "simulated-sface-128"
ENROLLMENT = ("SELECT e.member_id, e.agreed_at, e.withdrawn_at, (r.reference_id IS NOT NULL) AS has_reference "
              "FROM face_enrollments e LEFT JOIN face_references r ON r.member_id = e.member_id "
              "WHERE e.member_id = %s")


class SqlRecognitionStore:
    def __init__(self, settings, cipher):
        self.settings, self.cipher = settings, cipher

    def enrollment(self, member_id):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            row = cursor.execute(ENROLLMENT, (member_id,)).fetchone()
            return Enrollment(**row) if row else None

    def save_reference(self, member_id, embedding, quality, at):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                "INSERT INTO face_enrollments (member_id, agreed_at) VALUES (%s, %s) ON CONFLICT (member_id) "
                "DO UPDATE SET agreed_at = EXCLUDED.agreed_at, withdrawn_at = NULL, version = face_enrollments.version + 1",
                (member_id, at))
            cursor.execute("DELETE FROM face_references WHERE member_id = %s", (member_id,))
            cursor.execute(
                "INSERT INTO face_references (reference_id, member_id, encrypted_embedding, model_tag, quality_score) "
                "VALUES (%s, %s, %s, %s, %s)", (uuid4(), member_id, self.cipher.seal(embedding), MODEL_TAG, quality))
            return Enrollment(**cursor.execute(ENROLLMENT, (member_id,)).fetchone())

    def withdraw(self, member_id, at):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            active = cursor.execute(
                "SELECT member_id FROM face_enrollments WHERE member_id = %s AND withdrawn_at IS NULL FOR UPDATE",
                (member_id,)).fetchone()
            if active is None:
                return None
            cursor.execute("UPDATE identity_contexts SET revoked_at = %s WHERE member_id = %s AND revoked_at IS NULL",
                           (at, member_id))
            cursor.execute("DELETE FROM face_references WHERE member_id = %s", (member_id,))
            cursor.execute("UPDATE face_enrollments SET withdrawn_at = GREATEST(%s, agreed_at), version = version + 1 "
                           "WHERE member_id = %s", (at, member_id))
            return Enrollment(**cursor.execute(ENROLLMENT, (member_id,)).fetchone())

    def references(self):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute(
                "SELECT r.reference_id, r.member_id, r.encrypted_embedding FROM face_references r "
                "JOIN face_enrollments e ON e.member_id = r.member_id WHERE e.withdrawn_at IS NULL").fetchall()
            return [StoredReference(r["reference_id"], r["member_id"], self.cipher.open(bytes(r["encrypted_embedding"])))
                    for r in rows]
