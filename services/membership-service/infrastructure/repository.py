"""SQL transactions connect only to the Membership database."""
from uuid import uuid4

from psycopg.rows import dict_row

from domain.models import Membership, MembershipNotFound, RenewalConflict, RenewalEvent, StaleRenewal

MEMBERSHIP_COLUMNS = "member_id, start_date, expiry_date, whatsapp_number, version, updated_at"
EVENT_SELECT = (
    "SELECT o.feed_sequence AS sequence, o.event_id, r.renewal_id, r.member_id, r.previous_expiry, r.revised_expiry "
    "FROM renewal_outbox o JOIN renewal_records r ON r.renewal_id = o.renewal_id ")


class SqlMembershipStore:
    def __init__(self, settings):
        self.settings = settings

    def insert(self, membership):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            row = cursor.execute(
                "INSERT INTO memberships (member_id, start_date, expiry_date, whatsapp_number) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT (member_id) DO NOTHING RETURNING " + MEMBERSHIP_COLUMNS,
                (membership.member_id, membership.start_date, membership.expiry_date, membership.whatsapp_number),
            ).fetchone()
            if row:
                return Membership(**row), True
            row = cursor.execute("SELECT " + MEMBERSHIP_COLUMNS + " FROM memberships WHERE member_id = %s",
                                 (membership.member_id,)).fetchone()
            return Membership(**row), False

    def find(self, member_id):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            row = cursor.execute("SELECT " + MEMBERSHIP_COLUMNS + " FROM memberships WHERE member_id = %s",
                                 (member_id,)).fetchone()
            return Membership(**row) if row else None

    def renew(self, renewal):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            # Lock the membership row: concurrent renewals of one member are applied one at a time.
            row = cursor.execute("SELECT " + MEMBERSHIP_COLUMNS + " FROM memberships WHERE member_id = %s FOR UPDATE",
                                 (renewal.member_id,)).fetchone()
            if row is None:
                raise MembershipNotFound
            known = cursor.execute(EVENT_SELECT + "WHERE r.renewal_id = %s", (renewal.renewal_id,)).fetchone()
            if known:
                same = (known["member_id"], known["previous_expiry"], known["revised_expiry"]) == (
                    renewal.member_id, renewal.previous_expiry, renewal.revised_expiry)
                if not same:
                    raise RenewalConflict
                return Membership(**row), RenewalEvent(**known), False
            if row["expiry_date"] != renewal.previous_expiry:
                raise StaleRenewal
            updated = cursor.execute(
                "UPDATE memberships SET expiry_date = %s, version = version + 1, updated_at = clock_timestamp() "
                "WHERE member_id = %s RETURNING " + MEMBERSHIP_COLUMNS,
                (renewal.revised_expiry, renewal.member_id)).fetchone()
            cursor.execute(
                "INSERT INTO renewal_records (renewal_id, member_id, previous_expiry, revised_expiry, recorded_by) "
                "VALUES (%s, %s, %s, %s, %s)",
                (renewal.renewal_id, renewal.member_id, renewal.previous_expiry, renewal.revised_expiry,
                 renewal.recorded_by))
            # The feed row stays locked until commit, so a reader never skips a slower transaction.
            sequence = cursor.execute(
                "UPDATE renewal_feed_state SET last_sequence = last_sequence + 1 "
                "WHERE feed_name = 'renewals' RETURNING last_sequence").fetchone()["last_sequence"]
            event_id = uuid4()
            cursor.execute("INSERT INTO renewal_outbox (event_id, feed_sequence, renewal_id) VALUES (%s, %s, %s)",
                           (event_id, sequence, renewal.renewal_id))
            return Membership(**updated), RenewalEvent(sequence, event_id, renewal.renewal_id, renewal.member_id,
                                                       renewal.previous_expiry, renewal.revised_expiry), True

    def renewals(self, after, limit):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute(EVENT_SELECT + "WHERE o.feed_sequence > %s ORDER BY o.feed_sequence LIMIT %s",
                                  (after, limit)).fetchall()
            return [RenewalEvent(**row) for row in rows]
