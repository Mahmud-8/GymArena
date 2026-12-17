# Face Recognition Management

Owner: Mohamed Soliman ([@xchan404](https://github.com/xchan404))

Interface: `IRecognition`

Requirements: FR-11, FR-12 (story US-22/GYM-46)

Optional face enrollment with explicit agreement, withdrawal that removes the stored reference, and face suggestions that only ever suggest a profile. The member code stays the alternative at all times.

- Entry point: `api/routes.py`. Layers: `domain/` (rules), `application/` (use cases), `infrastructure/` (PostgreSQL, reference encryption, member-session introspection, the prototype camera).
- Schema: `db/001_initial.sql`, using `face_enrollments`, `face_references` and `identity_contexts`.
- Face references are encrypted with `RECOGNITION_REFERENCE_KEY_FILE`. Compose bootstrap and `scripts/k8s_local.py` generate it, and it is never stored in the database.
- The kiosk uses it through member-service: http://localhost:8105/kiosk/
- See [face recognition](../../docs/face-recognition.md) for the rules, the API and the checks.
