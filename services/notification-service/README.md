# Notification Management

Owner: Ahmed Ebrahim ([@AhmedEbrahem25](https://github.com/AhmedEbrahem25))

Interface: `INotifications`

Requirements: FR-07, FR-08 (stories US-14/GYM-24 and US-16/GYM-48)

Schedules WhatsApp renewal reminders, cancels obsolete ones after a renewal, rechecks the current expiry before sending, and sends follow-up based only on approved challenge activity.

- Entry point: `api/routes.py`. Layers: `domain/` (rules), `application/` (use cases), `infrastructure/` (PostgreSQL, the Membership and Score HTTP readers, the WhatsApp gateway adapter).
- Schema: `db/001_initial.sql`, plus `db/002_reminder_defaults.sql`, which seeds the default policy (10:00 Africa/Cairo; 7, 3 and 1 days before expiry).
- Notification console: http://localhost:8104/console/
- API reference: http://localhost:8104/docs
- See [notifications](../../docs/notifications.md) for the rules, the API and the checks.
