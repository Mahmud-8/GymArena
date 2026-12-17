# Member Management

Owner: Mohamed Soliman ([@xchan404](https://github.com/xchan404))

Interface: `IMemberProfile`

Requirements: FR-09, FR-10 (stories US-17/GYM-17, US-18/GYM-18, US-19/GYM-26, US-20/GYM-27, and the kiosk gateway of US-22/GYM-46)

Owns member IDs, profile fields, private member codes and confirmed, timestamped scale readings.

- Registration with a reusable private code, member confirmation and protected profile correction. See [member registration](../../docs/member-registration.md).
- The kiosk gateway for optional face enrollment. See [face recognition](../../docs/face-recognition.md).
- Scale readings the member confirms or rejects, and a weight history only that member can read. See [weight measurements](../../docs/weight-measurements.md).

- Entry point: `api/routes.py`. Layers: `domain/` (registration and measurement rules), `application/` (use cases), `infrastructure/` (PostgreSQL, member confirmation and the recognition client).
- Schema: `db/001_initial.sql`, plus `db/002_registration_requests.sql` and `db/003_scale_readings.sql`, which the service applies at start-up.
- Kiosk (React, built into the image): http://localhost:8105/kiosk/
- API reference: http://localhost:8105/docs
- Start all services from the repository root: `docker compose up`
