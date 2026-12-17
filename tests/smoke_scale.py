"""Smoke checks of scale readings and weight history (US-19, US-20) through the kiosk on the Compose stack.

Usage: python tests/smoke_scale.py [--report path.json]
Needs `docker compose up -d --wait`; MEMBER_PORT overrides 8105.
"""
import argparse
import http.cookiejar
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEMBER = f"http://127.0.0.1:{os.environ.get('MEMBER_PORT', '8105')}"
checks = []


class Kiosk:
    """One browser: its own cookie jar, like a member at the kiosk."""

    def __init__(self):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.csrf, self.member = "", None

    def call(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(MEMBER + path, data=data, method=method, headers={
            "Content-Type": "application/json", "X-CSRF-Token": self.csrf, **(headers or {})})
        try:
            with self.opener.open(request, timeout=15) as response:
                return response.status, json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"null")

    def register(self, name):
        _, session = self.call("POST", "/api/members", {"full_name": name, "age": 22},
                               headers={"Idempotency-Key": str(uuid.uuid4())})
        self.csrf, self.member = session["csrf_token"], session["member"]
        return self.member["member_id"]

    def weigh(self, **scale):
        return self.call("POST", f"/api/members/{self.member['member_id']}/weight-readings", {"connected": True, **scale})

    def decide(self, reading_id, action):
        return self.call("POST", f"/api/members/{self.member['member_id']}/weight-readings/{reading_id}/{action}")

    def history(self, member_id=None):
        return self.call("GET", f"/api/members/{member_id or self.member['member_id']}/weight-history")


def check(name, condition):
    checks.append({"check": name, "passed": bool(condition)})
    print(("PASS " if condition else "FAIL ") + name)
    if not condition:
        raise SystemExit(1)


def ready():
    for _ in range(60):
        try:
            with urllib.request.urlopen(MEMBER + "/health/ready", timeout=5) as response:
                if response.status == 200:
                    return True
        except OSError:
            pass
        time.sleep(2)
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report")
    args = parser.parse_args()
    check("member service ready", ready())
    soliman, other = Kiosk(), Kiosk()
    member = soliman.register("Mohamed Soliman")
    check("no saved weight at first", soliman.history()[1] == {"latest": None, "earlier": []})

    status, shown = soliman.weigh(weight_kg=78.36, stable=True)
    check("AC-19.1 a stable reading is shown for confirmation",
          status == 201 and shown["status"] == "PENDING_CONFIRMATION" and shown["weight_kg"] == 78.4)
    status, confirmed = soliman.decide(shown["reading_id"], "confirm")
    check("AC-19.2 confirming saves a timestamped measurement", status == 200 and confirmed["decided_at"])
    _, rejected = soliman.weigh(weight_kg=120, stable=True)
    check("AC-19.2 rejecting saves nothing", soliman.decide(rejected["reading_id"], "reject")[1]["status"] == "DISCARDED")
    _, second = soliman.weigh(weight_kg=77.9, stable=True)
    soliman.decide(second["reading_id"], "confirm")
    history = soliman.history()[1]
    check("AC-20.1 latest accepted reading first, then earlier ones",
          history["latest"]["weight_kg"] == 77.9 and [m["weight_kg"] for m in history["earlier"]] == [78.4])
    check("a decided reading cannot be decided again (409)", soliman.decide(second["reading_id"], "reject")[0] == 409)

    status, body = soliman.call("POST", f"/api/members/{member}/weight-readings", {"connected": False})
    check("AC-20.2 unavailable scale gives a clear error (503)", status == 503 and "unchanged" in body["detail"])
    status, body = soliman.weigh(weight_kg=77, stable=False)
    check("AC-20.2 unstable reading refused (422)", status == 422 and "not stable" in body["detail"])
    check("AC-20.2 out-of-range reading refused (422)", soliman.weigh(weight_kg=350, stable=True)[0] == 422)
    check("AC-20.2 last accepted reading unchanged", soliman.history()[1]["latest"]["weight_kg"] == 77.9)

    other.register("Other Member")
    check("AC-20.3 another member cannot read the history (403)", other.history(member)[0] == 403)
    check("AC-20.3 an unknown member id gets the same answer (403)", other.history(str(uuid.uuid4()))[0] == 403)
    _, pending = soliman.weigh(weight_kg=76, stable=True)
    path = f"/api/members/{other.member['member_id']}/weight-readings/{pending['reading_id']}/confirm"
    check("AC-20.3 another member cannot confirm someone else's reading (404)", other.call("POST", path)[0] == 404)
    anonymous = Kiosk()
    check("AC-20.3 no member session is refused (401)", anonymous.history(member)[0] == 401)

    subprocess.run(["docker", "compose", "restart", "member-service"], cwd=ROOT, check=True, capture_output=True)
    check("member service ready after restart", ready())
    check("weight history persists across a restart", soliman.history()[1]["latest"]["weight_kg"] == 77.9)

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps({"scope": "scale readings and weight history", "checks": checks},
                                                indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
