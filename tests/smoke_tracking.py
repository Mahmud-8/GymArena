"""Smoke checks of the exercise-tracking slice against the running Compose stack (US-02, US-04).

Usage: python tests/smoke_tracking.py [--report path.json]
Needs `docker compose up -d --wait`; TRACKING_PORT overrides the host port 8101.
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
BASE = f"http://127.0.0.1:{os.environ.get('TRACKING_PORT', '8101')}"
checks = []


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"null")


def check(name, condition):
    checks.append({"check": name, "passed": bool(condition)})
    print(("PASS " if condition else "FAIL ") + name)
    if not condition:
        raise SystemExit(1)


def frame(knee=170, arms=False, feet=False, vis=0.95):
    return {"knee_angle": knee, "arms_up": arms, "feet_apart": feet, "visibility": vis}


def feed(session, position, frames):
    return [call("POST", f"/api/tracking/sessions/{session}/participants/{position}/frames", f)[1] for f in frames]


def wait_ready():
    for _ in range(60):
        try:
            if call("GET", "/health/ready")[0] == 200:
                return True
        except OSError:
            pass
        time.sleep(2)
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report")
    args = parser.parse_args()

    session = uuid.uuid4()
    base = f"/api/tracking/sessions/{session}"
    check("service is ready", wait_ready())
    status, _ = call("POST", base + "/participants", {"position": 1, "member_id": str(uuid.uuid4()), "exercise": "SQUAT"})
    check("position 1 assigned (201)", status == 201)
    status, _ = call("POST", base + "/participants", {"position": 2, "member_id": str(uuid.uuid4()), "exercise": "JUMPING_JACK"})
    check("position 2 assigned (201)", status == 201)
    check("counting resumed", call("POST", base + "/resume")[1]["events"] == ["COUNTING_RESUMED"])

    squat = feed(session, 1, [frame(170), frame(130), frame(85), frame(130), frame(170)])
    check("AC-02.1 full squat accepted once", [r["repetition_accepted"] for r in squat].count(True) == 1)
    view = call("GET", base)[1]
    check("AC-02.1 only position 1 count changed",
          [p["accepted_count"] for p in view["participants"]] == [1, 0])
    shallow = feed(session, 1, [frame(125), frame(170)])
    check("AC-02.2 shallow squat shows SQUAT_DEPTH", shallow[-1]["cue"]["code"] == "SQUAT_DEPTH")
    blurred = feed(session, 1, [frame(125, vis=0.7), frame(170, vis=0.7)])
    check("AC-02.2 unclear evidence gives no cue", all(r["cue"] is None for r in blurred))
    check("AC-02.2 arms cue for jumping jack", feed(session, 2, [frame(), frame(feet=True)])[-1]["cue"]["code"] == "ARMS_UP")

    feed(session, 1, [frame(170), frame(85)])
    paused = call("POST", base + "/pause")[1]
    check("AC-04.1 pause discards the partial cycle", "PARTIAL_DISCARDED" in paused["events"])
    during = feed(session, 1, [frame(170), frame(85), frame(170)])
    check("AC-04.1 nothing counted while paused", not any(r["repetition_accepted"] for r in during))
    feed(session, 2, [frame(vis=0.1)])
    status, _ = call("POST", base + "/resume")
    check("AC-04.2 resume refused while position 2 is lost (409)", status == 409)
    restored = feed(session, 2, [frame()])[0]
    check("AC-04.2 reliable status reported", restored["events"] == ["TRACKING_RESTORED", "SESSION_RELIABLE"])
    check("AC-04.2 counting waits for resume", call("GET", base)[1]["active"] is False)
    call("POST", base + "/resume")
    after = feed(session, 1, [frame(170), frame(85), frame(170)])
    check("AC-04.3 one new full cycle is one repetition",
          [r["repetition_accepted"] for r in after].count(True) == 1 and after[-1]["accepted_count"] == 2)

    subprocess.run(["docker", "compose", "restart", "exercise-tracking-service"], cwd=ROOT, check=True,
                   capture_output=True)
    check("service ready after restart", wait_ready())
    view = call("GET", base)[1]
    check("counts and state persist across a restart",
          [p["accepted_count"] for p in view["participants"]] == [2, 0] and view["active"] is True)
    metrics = urllib.request.urlopen(BASE + "/metrics", timeout=10).read().decode()
    check("Prometheus exposes the repetition counter", "gymarena_repetitions_accepted_total" in metrics)

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps({"scope": "exercise tracking slice", "checks": checks}, indent=2),
                                     encoding="utf-8")


if __name__ == "__main__":
    main()
