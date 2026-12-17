# Notifications: obsolete reminders and follow-up

This slice implements US-14/GYM-24 (FR-07.3, FR-07.5) and US-16/GYM-48 (FR-08.4 to FR-08.6) in `services/notification-service`. The rules match the Java domain model in `domain-java/src/main/java/com/gymarena/notification`.

Notification Management reads two services through their APIs, never their databases:
- Membership Management: the current expiry and WhatsApp number (`GET /api/memberships/{id}`), and the ordered renewal feed (`GET /api/membership-renewals`).
- Score Management: approved activity (`GET /api/scoring/members/{id}/approved-summary`). A 404 there means no approved camera session.

## Rules

- **Scheduling.** There is one reminder per enabled offset (7, 3 and 1 days) for the current expiry, due at 10:00 gym time. The unique key (member, expiry, offset, channel) makes scheduling repeatable.
- **AC-14.1.** A committed renewal event cancels the PENDING and CLAIMED reminders of the previous expiry and schedules reminders for the revised expiry. Both happen in one transaction with the feed cursor.
- **AC-14.2.** Events at or below the stored cursor (`renewal_cursors`) change nothing, so a repeated event never recreates cancelled reminders.
- **AC-14.3.** The reminder worker (`POST /api/notifications/reminder-runs`) claims due jobs with `FOR UPDATE SKIP LOCKED` and rechecks each one against the current expiry before sending.
  - If the expiry changed, the job is cancelled (suppressed), even when the renewal event has not been read yet.
  - If Membership Management does not answer, the job goes back to PENDING and nothing is sent.
- **AC-16.1.** A summary or invitation is built from Score Management's approved results only. It is sent once per latest approved result (`dedupe_key`) and stored in `message_records` with the member ID.
- **AC-16.2.** Without an approved camera-session record, the status is `NO_RECORDED_CAMERA_SESSION`: "No recorded camera session for this member. This does not mean the member was absent from the gym." No message is sent.

The WhatsApp adapter is a prototype (`LoggingWhatsAppGateway`). It returns a provider message ID like the Cloud API does, and numbers starting with `+999` simulate a refusal. The real adapter needs a WhatsApp Business account and approved templates.

## API

| Method/path | Behavior |
| --- | --- |
| POST `/api/notifications/reminders/{member_id}` | Schedules reminders for the member's current expiry. Returns 404 if there is no membership. |
| GET `/api/notifications/reminders/{member_id}` | The member's reminder jobs with their status. |
| POST `/api/notifications/renewal-events` | Applies one renewal event (push). A repeated event returns `applied: false`. |
| POST `/api/notifications/renewal-feed/sync` | Reads and applies the Membership renewal feed after the cursor. |
| POST `/api/notifications/reminder-runs` | Runs the reminder worker. `as_of` lets the demo run it as of a later date. |
| GET `/api/notifications/members/{member_id}/follow-up-status` | Approved activity summary, or `NO_RECORDED_CAMERA_SESSION`. |
| POST `/api/notifications/members/{member_id}/follow-ups` | `kind`: SUMMARY or INVITATION. |
| GET `/api/notifications/members/{member_id}/messages` | Message history linked to the member. |

## Checks

- `tests/unit/test_notification_service.py`: TC-NTS-10 to TC-NTS-28.
- `tests/smoke_notifications.py`: runs against the Compose stack across Membership and Notification Management.
