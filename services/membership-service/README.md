# Membership Management

Owner: Mahmoud Emad ([@Mahmud-8](https://github.com/Mahmud-8))

Interface: `IMembership`

Requirements: FR-03, FR-04

Records memberships, renews them once per request, and publishes the ordered renewal feed that Notification Management reads to cancel obsolete reminders (US-14).

- Entry point: `api/routes.py`. Layers: `domain/` (rules), `application/` (use cases), `infrastructure/` (PostgreSQL).
- Schema: `db/001_initial.sql`, using `memberships`, `renewal_records`, `renewal_outbox` and `renewal_feed_state`.
- Membership desk: http://localhost:8102/console/
- API reference: http://localhost:8102/docs

| Method/path | Behavior |
| --- | --- |
| POST `/api/memberships` | Records a member's membership: start and expiry dates, and the WhatsApp number in E.164 form. Returns 201 for a new membership, 200 for the same terms again, and 409 for different terms. |
| GET `/api/memberships/{member_id}` | Current expiry, status (ACTIVE/EXPIRED), WhatsApp number and version. Notification Management rechecks this before sending a reminder. |
| POST `/api/memberships/{member_id}/renewals` | `renewal_id`, `previous_expiry`, `revised_expiry` and `recorded_by`. In one transaction it locks the membership, moves the expiry, stores the renewal record and appends one feed event. A retry with the same `renewal_id` returns the same event (200). A stale `previous_expiry` or a reused ID with other dates returns 409. |
| GET `/api/membership-renewals?after=&limit=` | Ordered renewal events with `next_cursor` and `has_more`. |

Checks:
- `tests/unit/test_membership_service.py`: TC-MSH-10 to TC-MSH-18.
- `tests/smoke_membership.py`: runs against the Compose stack, including persistence after a restart.
