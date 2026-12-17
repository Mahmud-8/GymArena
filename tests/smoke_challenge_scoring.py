"""Smoke checks of the challenge and scoring slice (US-27, US-30) and the approved-activity follow-up (AC-16.1).

Usage: python tests/smoke_challenge_scoring.py [--report path.json]
Needs `docker compose up -d --wait`. CHALLENGE_PORT, SCORING_PORT, MEMBERSHIP_PORT and NOTIFICATION_PORT
override 8107, 8108, 8102 and 8104.
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

CHALLENGE = f"http://127.0.0.1:{os.environ.get('CHALLENGE_PORT', '8107')}"
SCORING = f"http://127.0.0.1:{os.environ.get('SCORING_PORT', '8108')}"
MEMBERSHIP = f"http://127.0.0.1:{os.environ.get('MEMBERSHIP_PORT', '8102')}"
NOTIFICATION = f"http://127.0.0.1:{os.environ.get('NOTIFICATION_PORT', '8104')}"
SQUAT_LEVEL_2 = "c4a11e00-0001-4000-8000-000000000002"
TRAINER = "7a1e0000-0000-4000-8000-0000000000a1"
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


def player(member, name, reps, seconds=None):
    return {"member_id": member, "display_name": name, "repetitions": reps, "target": 15, "completion_points": 15,
            "timeout_deduction": 3, "target_reached_after_ms": seconds * 1000 if seconds else None}


def outcome(a, b, status="VALID_COMPLETED"):
    return {"session_id": str(uuid.uuid4()), "status": status, "ranked": True, "time_limit_reached": True,
            "winner_rule": "FIRST_TO_TARGET", "exercise": "SQUAT", "challenge_level": 2,
            "rule_version_id": SQUAT_LEVEL_2, "participants": [a, b]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report")
    args = parser.parse_args()
    check("all four services ready", all(wait_ready(b) for b in (CHALLENGE, SCORING, MEMBERSHIP, NOTIFICATION)))
    ahmed, hegazy = str(uuid.uuid4()), str(uuid.uuid4())

    # AC-27.1: the next challenge is the approved target for the confirmed level.
    rules = call(CHALLENGE, "GET", "/api/challenges/rules?exercise=SQUAT")[1]
    check("trainer-approved rules seeded for 3 levels", [r["level"] for r in rules] == [1, 2, 3])
    status, _ = call(CHALLENGE, "POST", f"/api/challenges/members/{hegazy}/next", {"exercise": "SQUAT"})
    check("no challenge before a trainer-approved level", status == 409)
    call(CHALLENGE, "POST", f"/api/challenges/members/{hegazy}/assessments", {
        "exercise": "SQUAT", "observed_repetitions": 14, "active_ms": 60000, "trainer_id": TRAINER, "approved_level": 2})
    first = call(CHALLENGE, "POST", f"/api/challenges/members/{hegazy}/next", {"exercise": "SQUAT"})[1]
    check("AC-27.1 approved level-2 target assigned", first["rule"]["level"] == 2 and first["rule"]["target_repetitions"] == 15)

    # AC-30.1: a redelivered outcome changes no balance.
    win = outcome(player(ahmed, "Ahmed", 15, 41), player(hegazy, "Hegazy", 15, 38))
    status, receipt = call(SCORING, "POST", "/api/scoring/outcomes", win)
    check("AC-30.2 first to target wins", status == 201 and receipt["winner_member_id"] == hegazy)
    status, again = call(SCORING, "POST", "/api/scoring/outcomes", win)
    check("AC-30.1 redelivery applied nothing", status == 200 and again["applied"] is False and again == {**receipt, "applied": False})
    board = {r["member_id"]: r["leaderboard_points"] for r in call(SCORING, "GET", "/api/scoring/leaderboard?limit=100")[1]}
    check("AC-30.1 balances counted once", board.get(hegazy) == 15 and board.get(ahmed) == 15)
    changed = {**win, "status": "INCOMPLETE"}
    check("changed outcome for a scored session refused", call(SCORING, "POST", "/api/scoring/outcomes", changed)[0] == 409)

    # AC-30.3: an unfinished competition has no automatic winner and no points.
    stopped = outcome(player(ahmed, "Ahmed", 3), player(hegazy, "Hegazy", 15, 30), status="STOPPED")
    receipt = call(SCORING, "POST", "/api/scoring/outcomes", stopped)[1]
    check("AC-30.3 stopped session has no automatic winner",
          receipt["result"] == "NO_AUTOMATIC_WINNER" and receipt["winner_member_id"] is None
          and set(receipt["points"].values()) == {0})

    # AC-27.3: the stopped attempt does not adapt the target; AC-27.2 two valid results step up once.
    check("AC-27.3 unfinished attempt keeps the target",
          call(CHALLENGE, "POST", f"/api/challenges/members/{hegazy}/next", {"exercise": "SQUAT"})[1]["rule"]["level"] == 2)
    call(SCORING, "POST", "/api/scoring/outcomes", outcome(player(ahmed, "Ahmed", 12), player(hegazy, "Hegazy", 15, 36)))
    up = call(CHALLENGE, "POST", f"/api/challenges/members/{hegazy}/next", {"exercise": "SQUAT"})[1]
    check("AC-27.2 two valid results step up one approved level", up["rule"]["level"] == 3 and up["adaptation"] == "UP")

    # AC-16.1 on the real stack: Notification Management reads the approved summary from Score Management.
    call(MEMBERSHIP, "POST", "/api/memberships", {"member_id": hegazy, "start_date": "2026-12-01",
                                                  "expiry_date": "2027-01-01", "whatsapp_number": "+201001234568"})
    summary = call(SCORING, "GET", f"/api/scoring/members/{hegazy}/approved-summary")[1]
    check("approved summary counts only valid sessions", summary["approved_sessions"] == 2 and summary["wins"] == 2)
    status = call(NOTIFICATION, "GET", f"/api/notifications/members/{hegazy}/follow-up-status")[1]
    check("AC-16.1 follow-up status sees approved activity", status["summary"]["approved_sessions"] == 2)
    sent = call(NOTIFICATION, "POST", f"/api/notifications/members/{hegazy}/follow-ups", {"kind": "SUMMARY"})[1]
    check("AC-16.1 summary follow-up sent once", sent["message"] is not None and sent["message"]["status"] == "ACCEPTED")
    repeat = call(NOTIFICATION, "POST", f"/api/notifications/members/{hegazy}/follow-ups", {"kind": "SUMMARY"})[1]
    check("AC-16.1 repeated follow-up not resent", repeat["status"] == "ALREADY_SENT")

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps({"scope": "challenge and scoring slice", "checks": checks}, indent=2),
                                     encoding="utf-8")


if __name__ == "__main__":
    main()
