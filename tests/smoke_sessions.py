"""Smoke checks of the session slice on the running stack (US-09 to US-12).

A real 1v1 runs through Challenge (rule snapshot), Exercise Tracking (pose frames and the joint
pause), Session (common timer and states) and Scoring (one winner, no penalty for a stop).

Usage: python tests/smoke_sessions.py [--report path.json]
Needs `docker compose up -d --wait`. SESSION_PORT, TRACKING_PORT, CHALLENGE_PORT and SCORING_PORT
override 8103, 8101, 8107 and 8108.
"""
import argparse
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SESSION = f"http://127.0.0.1:{os.environ.get('SESSION_PORT', '8103')}"
TRACKING = f"http://127.0.0.1:{os.environ.get('TRACKING_PORT', '8101')}"
CHALLENGE = f"http://127.0.0.1:{os.environ.get('CHALLENGE_PORT', '8107')}"
SCORING = f"http://127.0.0.1:{os.environ.get('SCORING_PORT', '8108')}"
TRAINER = "7a1e0000-0000-4000-8000-0000000000a1"
SQUAT_LEVEL_2 = "c4a11e00-0001-4000-8000-000000000002"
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


def frame(knee=170, visibility=0.95):
    return {"knee_angle": knee, "arms_up": False, "feet_apart": False, "visibility": visibility}


def squats(session_id, position, count):
    for _ in range(count):
        for knee in (170, 130, 85, 130, 170):
            call(TRACKING, "POST", f"/api/tracking/sessions/{session_id}/participants/{position}/frames", frame(knee))


def approve(member, level=2):
    call(CHALLENGE, "POST", f"/api/challenges/members/{member}/assessments", {
        "exercise": "SQUAT", "observed_repetitions": 14, "active_ms": 60000, "trainer_id": TRAINER, "approved_level": level})


def create(mode, ranked, *people):
    return call(SESSION, "POST", "/api/sessions", {"mode": mode, "ranked": ranked, "exercise": "SQUAT", "participants": [
        {"member_id": member, "display_name": name, "position": i + 1} for i, (member, name) in enumerate(people)]})


def solo(member, name):
    status, view = create("SOLO", True, (member, name))
    sid = view["session_id"]
    call(TRACKING, "POST", f"/api/tracking/sessions/{sid}/participants/1/frames", frame())
    call(SESSION, "POST", f"/api/sessions/{sid}/start")
    return sid


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report")
    args = parser.parse_args()
    check("session, tracking, challenge and scoring ready", all(wait_ready(b) for b in (SESSION, TRACKING, CHALLENGE, SCORING)))
    ahmed, hegazy = str(uuid.uuid4()), str(uuid.uuid4())
    approve(ahmed)
    approve(hegazy)

    # US-09: confirmed members, a fixed rule snapshot, two distinct members for 1v1.
    status, _ = create("LOCAL_1V1", True, (ahmed, "Ahmed"), (ahmed, "Ahmed"))
    check("AC-09.4 the same member on both positions is rejected (422)", status == 422)
    status, duel = create("LOCAL_1V1", True, (ahmed, "Ahmed"), (hegazy, "Hegazy"))
    sid = duel["session_id"]
    check("AC-09.2 ranked 1v1 created with both positions",
          status == 201 and duel["ranked"] and [p["position"] for p in duel["participants"]] == [1, 2])
    check("AC-09.1 rule snapshot is the approved level-2 rule",
          duel["rule"]["rule_version_id"] == SQUAT_LEVEL_2 and duel["rule"]["target_repetitions"] == 15)
    approve(ahmed, 3)
    check("AC-09.3 a later trainer change does not alter the session rules",
          call(SESSION, "GET", f"/api/sessions/{sid}")[1]["rule"]["target_repetitions"] == 15)
    tracked = call(TRACKING, "GET", f"/api/tracking/sessions/{sid}")[1]
    check("tracking positions assigned by the session", [p["member_id"] for p in tracked["participants"]] == [ahmed, hegazy])

    # US-10: start only when every position is reliable; one common timer.
    call(TRACKING, "POST", f"/api/tracking/sessions/{sid}/participants/2/frames", frame(visibility=0.2))
    status, refused = call(SESSION, "POST", f"/api/sessions/{sid}/start")
    check("AC-10.1 start refused while position 2 is not tracked (409)", status == 409)
    call(TRACKING, "POST", f"/api/tracking/sessions/{sid}/participants/2/frames", frame())
    status, started = call(SESSION, "POST", f"/api/sessions/{sid}/start")
    check("AC-10.2 session ACTIVE and tracking counts for both", status == 200 and started["status"] == "ACTIVE"
          and call(TRACKING, "GET", f"/api/tracking/sessions/{sid}")[1]["active"] is True)
    squats(sid, 1, 3)
    squats(sid, 2, 2)

    # US-11: a joint pause; paused time does not count; resume needs confirmed assignments.
    call(TRACKING, "POST", f"/api/tracking/sessions/{sid}/participants/2/frames", frame(visibility=0.2))
    paused = call(SESSION, "POST", f"/api/sessions/{sid}/progress")[1]
    check("AC-11.1 lost tracking pauses the session and both counters",
          paused["status"] == "PAUSED" and paused["interruptions"][-1]["reason"] == "TRACKING_LOST"
          and call(TRACKING, "GET", f"/api/tracking/sessions/{sid}")[1]["active"] is False)
    check("counts kept at the pause", [p["accepted_count"] for p in paused["participants"]] == [3, 2])
    time.sleep(2)
    still = call(SESSION, "GET", f"/api/sessions/{sid}")[1]
    check("AC-11.2 paused wall-clock time does not advance the active timer", still["active_ms"] == paused["active_ms"])
    call(TRACKING, "POST", f"/api/tracking/sessions/{sid}/participants/2/frames", frame())
    status, _ = call(SESSION, "POST", f"/api/sessions/{sid}/resume", {"assignments_confirmed": False, "confirmed_by": "TRAINER"})
    check("AC-11.3 reliable poses alone do not resume (409)", status == 409)
    status, resumed = call(SESSION, "POST", f"/api/sessions/{sid}/resume", {"assignments_confirmed": True, "confirmed_by": "TRAINER"})
    check("AC-11.3 confirmed assignments resume the same session", status == 200 and resumed["status"] == "ACTIVE")

    # US-10 / AC-10.3: one finisher does not end the other's allowance; both targets close it.
    squats(sid, 1, 12)
    one = call(SESSION, "POST", f"/api/sessions/{sid}/progress")[1]
    check("AC-10.3 one finisher alone keeps the session active",
          one["status"] == "ACTIVE" and one["participants"][0]["target_reached_after_ms"] is not None)
    squats(sid, 2, 13)
    done = call(SESSION, "POST", f"/api/sessions/{sid}/progress")[1]
    check("AC-10.3 all targets reached gives a valid finalized outcome", done["status"] == "VALID_COMPLETED")
    outcome = call(SESSION, "GET", f"/api/sessions/{sid}/outcome")[1]
    check("AC-12.3 the record shows members, counts, active time and validity",
          outcome["valid"] and [p["repetitions"] for p in outcome["participants"]] == [15, 15] and outcome["active_ms"] > 0)
    receipt = call(SCORING, "GET", f"/api/scoring/sessions/{sid}")[1]
    check("Scoring received the outcome once and named the first finisher",
          outcome["scored"] and receipt["result"] == "WINNER" and receipt["winner_member_id"] == ahmed)

    # US-12: discomfort, unresolved tracking and a restart close with an explicit status.
    stop = solo(hegazy, "Hegazy")
    squats(stop, 1, 2)
    stopped = call(SESSION, "POST", f"/api/sessions/{stop}/discomfort", {"reported_by": "PARTICIPANT", "position": 1})[1]
    stop_outcome = call(SESSION, "GET", f"/api/sessions/{stop}/outcome")[1]
    stop_receipt = call(SCORING, "GET", f"/api/scoring/sessions/{stop}")[1]
    check("AC-12.1 discomfort stop records its reason and no scoring penalty",
          stopped["status"] == "STOPPED" and stop_outcome["interruption_reason"] == "DISCOMFORT"
          and stop_receipt["points"][hegazy] == 0)
    lost = solo(ahmed, "Ahmed")
    call(SESSION, "POST", f"/api/sessions/{lost}/pause", {"reason": "POSITION_SWAP_UNCERTAIN", "position": 1})
    closed = call(SESSION, "POST", f"/api/sessions/{lost}/close", {"reason": "IDENTITY_UNRESOLVED"})[1]
    check("AC-12.2 unresolved identity closes INCOMPLETE without an automatic winner",
          closed["status"] == "INCOMPLETE" and call(SCORING, "GET", f"/api/scoring/sessions/{lost}")[1]["result"] == "NO_AUTOMATIC_WINNER")
    live = solo(hegazy, "Hegazy")
    squats(live, 1, 1)
    subprocess.run(["docker", "compose", "restart", "session-service"], cwd=ROOT, check=True, capture_output=True)
    check("session service ready after restart", wait_ready(SESSION))
    after = call(SESSION, "GET", f"/api/sessions/{live}/outcome")[1]
    check("AC-12.3 a restart ends the live attempt as INCOMPLETE with its counts",
          after["status"] == "INCOMPLETE" and after["interruption_reason"] == "APPLICATION_RESTART"
          and after["participants"][0]["repetitions"] == 1 and not after["valid"])
    check("the finished 1v1 is unchanged after the restart",
          call(SESSION, "GET", f"/api/sessions/{sid}/outcome")[1]["status"] == "VALID_COMPLETED")
    metrics = urllib.request.urlopen(SESSION + "/metrics", timeout=10).read().decode()
    check("Prometheus exposes the closed-session counter", "gymarena_sessions_closed_total" in metrics)

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps({"scope": "session slice", "checks": checks}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
