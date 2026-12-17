"""SQL for scale readings and weight history; connects only to the Member database."""
from psycopg.rows import dict_row

from domain.measurements import Measurement, WeightReading

READING_COLUMNS = "reading_id, member_id, weight_kg, read_at, status, decided_at"


class SqlMeasurementStore:
    def __init__(self, settings):
        self.settings = settings

    def save_reading(self, reading):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            row = cursor.execute(
                "INSERT INTO scale_readings (reading_id, member_id, weight_kg, read_at) VALUES (%s, %s, %s, %s) "
                "RETURNING " + READING_COLUMNS,
                (reading.reading_id, reading.member_id, reading.weight_kg, reading.read_at)).fetchone()
            return WeightReading(**row)

    def change_reading(self, reading_id, decide):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            row = cursor.execute("SELECT " + READING_COLUMNS + " FROM scale_readings WHERE reading_id = %s FOR UPDATE",
                                 (reading_id,)).fetchone()
            if row is None:
                return None
            reading = WeightReading(**row)
            decide(reading)
            cursor.execute("UPDATE scale_readings SET status = %s, decided_at = %s WHERE reading_id = %s",
                           (reading.status, reading.decided_at, reading.reading_id))
            if reading.status == "CONFIRMED":
                # AC-19.2: the timestamped measurement is saved in the same transaction as the decision.
                cursor.execute(
                    "INSERT INTO weight_measurements (measurement_id, member_id, weight_kg, captured_at, confirmed_at) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (reading.reading_id, reading.member_id, reading.weight_kg, reading.read_at, reading.decided_at))
            return reading

    def history(self, member_id, limit):
        with self.settings.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute(
                "SELECT measurement_id, weight_kg, captured_at, confirmed_at FROM weight_measurements "
                "WHERE member_id = %s ORDER BY confirmed_at DESC, measurement_id LIMIT %s", (member_id, limit)).fetchall()
            return [Measurement(**r) for r in rows]
