"""Smoke checks of the membership slice against the running Compose stack.

Usage: python tests/smoke_membership.py [--report path.json]
Needs `docker compose up -d --wait`; MEMBERSHIP_PORT overrides the host port 8102.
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
BASE = f"http://127.0.0.1:{os.environ.get('MEMBERSHIP_PORT', '8102')}"
checks = []


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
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
    member, staff = str(uuid.uuid4()), str(uuid.uuid4())
    check("service is ready", wait_ready())
    body = {"member_id": member, "start_date": "2026-11-24", "expiry_date": "2026-12-24",
            "whatsapp_number": "+201001234567"}
    check("membership recorded (201)", call("POST", "/api/memberships", body)[0] == 201)
    check("identical request is harmless (200)", call("POST", "/api/memberships", body)[0] == 200)
    check("different terms conflict (409)",
          call("POST", "/api/memberships", {**body, "expiry_date": "2027-02-01"})[0] == 409)
    after = call("GET", "/api/membership-renewals?after=0&limit=200")[1]
    while after["has_more"]:
        after = call("GET", f"/api/membership-renewals?after={after['next_cursor']}&limit=200")[1]
    cursor = after["next_cursor"]
    renewal = {"renewal_id": str(uuid.uuid4()), "previous_expiry": "2026-12-24", "revised_expiry": "2027-01-23",
               "recorded_by": staff}
    status, renewed = call("POST", f"/api/memberships/{member}/renewals", renewal)
    check("renewal recorded with one event (201)", status == 201 and renewed["membership"]["expiry_date"] == "2027-01-23")
    check("renewal retry returns the same event (200)",
          call("POST", f"/api/memberships/{member}/renewals", renewal)[1]["event"] == renewed["event"])
    stale = {**renewal, "renewal_id": str(uuid.uuid4()), "revised_expiry": "2027-02-23"}
    check("stale renewal refused (409)", call("POST", f"/api/memberships/{member}/renewals", stale)[0] == 409)
    feed = call("GET", f"/api/membership-renewals?after={cursor}")[1]["events"]
    check("feed has exactly the new renewal",
          [e["renewal_id"] for e in feed if e["member_id"] == member] == [renewal["renewal_id"]])
    subprocess.run(["docker", "compose", "restart", "membership-service"], cwd=ROOT, check=True, capture_output=True)
    check("service ready after restart", wait_ready())
    check("renewed expiry persists", call("GET", f"/api/memberships/{member}")[1]["expiry_date"] == "2027-01-23")
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps({"scope": "membership slice", "checks": checks}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
