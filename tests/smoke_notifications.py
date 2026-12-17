"""Smoke checks of the notification slice across Membership and Notification Management (US-14, US-16).

Usage: python tests/smoke_notifications.py [--report path.json]
Needs `docker compose up -d --wait`; MEMBERSHIP_PORT and NOTIFICATION_PORT override 8102 and 8104.
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

MEMBERSHIP = f"http://127.0.0.1:{os.environ.get('MEMBERSHIP_PORT', '8102')}"
NOTIFICATION = f"http://127.0.0.1:{os.environ.get('NOTIFICATION_PORT', '8104')}"
checks = []


def call(base, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"null")


def check(name, condition):
    checks.append({"check": name, "passed": bool(condition)})
    print(("PASS " if condition else "FAIL ") + name)
    if not condition:
        raise SystemExit(1)


def wait_ready(base):
    for _ in range(60):
        try:
            if call(base, "GET", "/health/ready")[0] == 200:
                return True
        except OSError:
            pass
        time.sleep(2)
    return False


def statuses(member, expiry):
    jobs = call(NOTIFICATION, "GET", f"/api/notifications/reminders/{member}")[1]
    return sorted(j["status"] for j in jobs if j["expected_expiry"] == expiry)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report")
    args = parser.parse_args()
    check("both services ready", wait_ready(MEMBERSHIP) and wait_ready(NOTIFICATION))
    staff = str(uuid.uuid4())

    # AC-14.1 / AC-14.2: renewal through the feed.
    a = str(uuid.uuid4())
    call(MEMBERSHIP, "POST", "/api/memberships", {"member_id": a, "start_date": "2026-11-24",
                                                  "expiry_date": "2026-12-24", "whatsapp_number": "+201001234567"})
    status, jobs = call(NOTIFICATION, "POST", f"/api/notifications/reminders/{a}")
    check("three reminders scheduled", status == 200 and len(jobs) == 3)
    call(NOTIFICATION, "POST", "/api/notifications/renewal-feed/sync")          # catch up with older events
    call(MEMBERSHIP, "POST", f"/api/memberships/{a}/renewals", {"renewal_id": str(uuid.uuid4()),
         "previous_expiry": "2026-12-24", "revised_expiry": "2027-01-23", "recorded_by": staff})
    report = call(NOTIFICATION, "POST", "/api/notifications/renewal-feed/sync")[1]
    check("AC-14.1 feed sync cancels 3 and schedules 3", report["processed"] >= 1 and report["cancelled"] >= 3)
    check("AC-14.1 old reminders cancelled", statuses(a, "2026-12-24") == ["CANCELLED"] * 3)
    replay = {"sequence": report["cursor"], "member_id": a, "previous_expiry": "2026-12-24", "revised_expiry": "2027-01-23"}
    check("AC-14.2 repeated event ignored",
          call(NOTIFICATION, "POST", "/api/notifications/renewal-events", replay)[1]["applied"] is False)
    check("AC-14.2 cancelled reminders not recreated", statuses(a, "2026-12-24") == ["CANCELLED"] * 3)

    # AC-14.3: renewal recorded but its event not read yet.
    b = str(uuid.uuid4())
    call(MEMBERSHIP, "POST", "/api/memberships", {"member_id": b, "start_date": "2026-11-24",
                                                  "expiry_date": "2026-12-28", "whatsapp_number": "+201001234568"})
    call(NOTIFICATION, "POST", f"/api/notifications/reminders/{b}")
    call(MEMBERSHIP, "POST", f"/api/memberships/{b}/renewals", {"renewal_id": str(uuid.uuid4()),
         "previous_expiry": "2026-12-28", "revised_expiry": "2027-01-27", "recorded_by": staff})
    run = call(NOTIFICATION, "POST", "/api/notifications/reminder-runs", {"as_of": "2026-12-21T09:00:00Z"})[1]
    check("AC-14.3 stale due reminder suppressed", statuses(b, "2026-12-28") == ["CANCELLED", "PENDING", "PENDING"])
    check("AC-14.3 nothing sent for member b",
          call(NOTIFICATION, "GET", f"/api/notifications/members/{b}/messages")[1] == [] and run is not None)

    # A reminder with the current expiry is sent once.
    run = call(NOTIFICATION, "POST", "/api/notifications/reminder-runs", {"as_of": "2027-01-16T09:00:00Z"})[1]
    sent = call(NOTIFICATION, "GET", f"/api/notifications/members/{a}/messages")[1]
    check("current reminder sent with a provider ID",
          len(sent) == 1 and sent[0]["kind"] == "RENEWAL" and sent[0]["provider_message_id"].startswith("wamid."))

    # AC-16.2: no approved camera-session record.
    status = call(NOTIFICATION, "GET", f"/api/notifications/members/{a}/follow-up-status")[1]
    check("AC-16.2 status says no recorded camera session",
          status["status"] == "NO_RECORDED_CAMERA_SESSION" and "does not mean the member was absent" in status["detail"])
    result = call(NOTIFICATION, "POST", f"/api/notifications/members/{a}/follow-ups", {"kind": "SUMMARY"})[1]
    check("AC-16.2 no follow-up sent", result["message"] is None)

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps({"scope": "notification slice", "checks": checks}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
