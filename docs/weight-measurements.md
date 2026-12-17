# Weight measurements: confirmed scale readings and history

This slice implements US-19/GYM-26 (FR-10.1, FR-10.2) and US-20/GYM-27 (FR-10.3, FR-10.4) in `services/member-service`. The rules match `MeasurementService`, `WeightReading` and `ScaleReading` in `domain-java/src/main/java/com/gymarena/member`.

A reading follows the state diagram `PENDING_CONFIRMATION -> CONFIRMED | DISCARDED`. Pending readings are kept in `scale_readings`. A confirmation writes the decision and the `weight_measurements` row in one transaction, under a row lock, so a double tap cannot save it twice.

The scale is simulated in this prototype. The kiosk's "Step on the scale" control posts the fields a connected scale supplies through `IScaleInput`: `connected`, `weight_kg` and `stable`. A real scale adapter would post the same body.

## Rules

- **AC-19.1.** A stable reading from 20 to 300 kg is shown for confirmation, rounded to 0.1 kg.
- **AC-19.2.** Confirming saves a measurement against the member's ID with the capture and confirmation times. Rejecting saves nothing. A decided reading cannot be decided again (409).
- **AC-20.1.** The history shows the latest accepted reading first, then earlier timestamped readings.
- **AC-20.2.** An unavailable scale (503) or an unstable or out-of-range reading (422) gives a clear message. Nothing is stored, and the last accepted reading is unchanged.
- **AC-20.3.** Only the confirmed member's own session can capture, decide or read. Another member, a staff key or an unknown member ID gets the same 403, so nothing is disclosed. No session gives 401. A reading that belongs to someone else answers 404 as if it did not exist. Every POST needs the kiosk CSRF token.

## API

| Method/path | Behavior |
| --- | --- |
| POST `/api/members/{member_id}/weight-readings` | The scale's reading for confirmation (201); 503 or 422 as above. |
| POST `/api/members/{member_id}/weight-readings/{reading_id}/confirm` | Saves the measurement. |
| POST `/api/members/{member_id}/weight-readings/{reading_id}/reject` | Discards the reading. |
| GET `/api/members/{member_id}/weight-history` | `latest` and `earlier` accepted readings. |

## Checks

- `tests/unit/test_member_service.py`: TC-MBR-36 to TC-MBR-41.
- `tests/smoke_scale.py`: runs against the Compose stack through the kiosk API, including persistence across a service restart.
