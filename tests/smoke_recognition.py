"""Smoke checks of face agreement withdrawal (US-22) through the kiosk on the Compose stack.

Usage: python tests/smoke_recognition.py [--report path.json]
Needs `docker compose up -d --wait`; MEMBER_PORT and RECOGNITION_PORT override 8105 and 8106.
"""
import argparse
import http.cookiejar
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

MEMBER = f"http://127.0.0.1:{os.environ.get('MEMBER_PORT', '8105')}"
RECOGNITION = f"http://127.0.0.1:{os.environ.get('RECOGNITION_PORT', '8106')}"
checks = []


class Kiosk:
    """One browser: its own cookie jar, like a member at the kiosk."""

    def __init__(self):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.csrf = ""

    def call(self, method, path, body=None, base=MEMBER, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(base + path, data=data, method=method, headers={
            "Content-Type": "application/json", "X-CSRF-Token": self.csrf, **(headers or {})})
        try:
            with self.opener.open(request, timeout=15) as response:
                return response.status, json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"null")

    def register(self, name):
        status, session = self.call("POST", "/api/members", {"full_name": name, "age": 22},
                                    headers={"Idempotency-Key": str(uuid.uuid4())})
        self.csrf = session["csrf_token"]
        return session["member"]


def check(name, condition):
    checks.append({"check": name, "passed": bool(condition)})
    print(("PASS " if condition else "FAIL ") + name)
    if not condition:
        raise SystemExit(1)


def ready(base):
    for _ in range(60):
        try:
            with urllib.request.urlopen(base + "/health/ready", timeout=5) as response:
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
    check("member and recognition services ready", ready(MEMBER) and ready(RECOGNITION))
    soliman, other = Kiosk(), Kiosk()
    member = soliman.register("Mohamed Soliman")
    path = f"/api/members/{member['member_id']}/face-enrollment"
    check("not enrolled at first", soliman.call("GET", path)[1]["status"] == "NOT_ENROLLED")
    check("agreement is required", soliman.call("POST", path, {"agreed": False})[0] == 422)
    check("member enrolls with agreement", soliman.call("POST", path, {"agreed": True})[1]["status"] == "ENROLLED")
    face = {"sample_label": member["member_id"]}
    check("face suggests the first name", soliman.call("POST", "/api/face-identifications", face)[1] == {
        "suggested": True, "first_name": "Mohamed"})

    other.register("Other Member")
    check("AC-22.3 another member cannot withdraw (403)", other.call("DELETE", path)[0] == 403)
    status, _ = other.call("DELETE", f"/api/recognition/enrollments/{member['member_id']}", base=RECOGNITION,
                           headers={"Authorization": "Bearer forged.token"})
    check("AC-22.3 a forged token at recognition-service is refused (401)", status == 401)
    status, _ = other.call("DELETE", f"/api/recognition/enrollments/{member['member_id']}", base=RECOGNITION)
    check("AC-22.3 no session at recognition-service is refused (401)", status == 401)
    check("AC-22.3 enrollment unchanged", soliman.call("GET", path)[1]["status"] == "ENROLLED")

    check("AC-22.1 member withdraws", soliman.call("DELETE", path)[1]["status"] == "WITHDRAWN")
    check("AC-22.1 face no longer suggests the profile",
          soliman.call("POST", "/api/face-identifications", face)[1]["suggested"] is False)
    fresh = Kiosk()
    status, session = fresh.call("POST", "/api/member-access", {"member_code": member["member_code"]})
    check("AC-22.2 member code still opens the profile", status == 200 and session["member"]["member_id"] == member["member_id"])
    check("withdrawing twice reports no active enrollment (404)", soliman.call("DELETE", path)[0] == 404)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps({"scope": "face agreement withdrawal", "checks": checks}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
