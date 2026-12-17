"""Smoke checks of comparable rankings, the shared board and the manager overview (US-32).

Usage: python tests/smoke_rankings.py [--report path.json]
Needs `docker compose up -d --wait`. SCORING_PORT and MEMBER_PORT override 8108 and 8105.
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
SCORING = f"http://127.0.0.1:{os.environ.get('SCORING_PORT', '8108')}"
MEMBER = f"http://127.0.0.1:{os.environ.get('MEMBER_PORT', '8105')}"
SQUAT_LEVEL_2 = "c4a11e00-0001-4000-8000-000000000002"
checks = []


def call(base, method, path, body=None, headers=None, opener=urllib.request.urlopen):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with opener(request, timeout=15) as response:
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


def score(*people, ranked=True, status="VALID_COMPLETED", level=2, session=None):
    body = {"session_id": session or str(uuid.uuid4()), "status": status, "ranked": ranked, "time_limit_reached": True,
            "winner_rule": "FIRST_TO_TARGET", "exercise": "SQUAT", "challenge_level": level,
            "rule_version_id": SQUAT_LEVEL_2, "participants": list(people)}
    call(SCORING, "POST", "/api/scoring/outcomes", body)
    return body


def board():
    return call(SCORING, "GET", "/api/scoring/board")[1]


def entry(snapshot, member):
    return next((s for s in snapshot["standings"] if s["member_id"] == member), None)


def staff_key():
    source = "import os\nfrom pathlib import Path\nprint(Path(os.environ['MEMBER_STAFF_KEY_FILE']).read_text().strip())"
    done = subprocess.run(["docker", "compose", "exec", "-T", "member-service", "python", "-", ], cwd=ROOT, input=source,
                          capture_output=True, text=True, check=True)
    return done.stdout.strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report")
    args = parser.parse_args()
    check("scoring and member services ready", wait_ready(SCORING) and wait_ready(MEMBER))

    # AC-32.4: a committed kiosk registration adds one zero-point entry to the shared board.
    kiosk = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())).open
    _, session = call(MEMBER, "POST", "/api/members", {"full_name": "Board Newcomer", "age": 24},
                      headers={"Idempotency-Key": str(uuid.uuid4())}, opener=kiosk)
    newcomer = session["member"]["member_id"]
    for _ in range(15):
        if entry(board(), newcomer):
            break
        time.sleep(1)
    joined = entry(board(), newcomer)
    check("AC-32.4 the new member appears on the board with 0 points", joined is not None and joined["points"] == 0)
    call(SCORING, "POST", "/api/scoring/registrations/sync")
    check("AC-32.4 a repeated sync adds no second entry",
          [s["member_id"] for s in board()["standings"]].count(newcomer) == 1)

    # AC-32.1 / AC-32.5: ranked valid results move the board and the comparable ranking.
    ahmed, hegazy, soliman = (str(uuid.uuid4()) for _ in range(3))
    before = board()["version"]
    duel = score(player(ahmed, "Ahmed", 15, 30), player(hegazy, "Hegazy", 15, 40))
    after = board()
    check("AC-32.5 an approved ranked workout commits a new board version", after["version"] == before + 1)
    check("AC-32.5 the board shows the new totals",
          entry(after, ahmed)["points"] == 15 and entry(after, hegazy)["points"] == 15)
    score(player(soliman, "Soliman", 9))
    ranking = call(SCORING, "GET", "/api/scoring/rankings?exercise=SQUAT&level=2")[1]
    mine = [r for r in ranking if r["member_id"] in (ahmed, hegazy, soliman)]
    check("AC-32.1 equal points share a position and lower points come after",
          [r["points"] for r in mine] == [15, 15, -3] and mine[0]["position"] == mine[1]["position"] < mine[2]["position"])
    check("AC-32.1 other levels are ranked separately",
          all(r["member_id"] not in (ahmed, hegazy) for r in call(SCORING, "GET", "/api/scoring/rankings?exercise=SQUAT&level=3")[1]))

    # AC-32.2, AC-32.7, AC-32.8, AC-32.9: nothing else moves the standings.
    version = board()["version"]
    score(player(ahmed, "Ahmed", 15, 20), ranked=False)
    score(player(hegazy, "Hegazy", 15, 20), status="STOPPED")
    score(player(soliman, "Soliman", 15, 20), status="INCOMPLETE")
    call(SCORING, "POST", "/api/scoring/outcomes", duel)
    still = board()
    check("AC-32.8/32.7/32.9 practice, stopped, incomplete and repeated outcomes change no board version",
          still["version"] == version)
    check("AC-32.2 the comparable ranking is unchanged",
          [r["points"] for r in call(SCORING, "GET", "/api/scoring/rankings?exercise=SQUAT&level=2")[1]
           if r["member_id"] in (ahmed, hegazy, soliman)] == [15, 15, -3])

    # AC-32.3: only an authorized manager opens the participation overview.
    check("AC-32.3 no staff key is refused (403)", call(SCORING, "GET", "/api/scoring/participation")[0] == 403)
    check("AC-32.3 a wrong staff key is refused (403)",
          call(SCORING, "GET", "/api/scoring/participation", headers={"X-Staff-Key": "0" * 64})[0] == 403)
    status, overview = call(SCORING, "GET", "/api/scoring/participation", headers={"X-Staff-Key": staff_key()})
    attempts = {m["member_id"]: m["approved_attempts"] for m in overview.get("members", [])}
    check("AC-32.3 the manager sees approved participation and the standings",
          status == 200 and attempts.get(ahmed) == 1 and attempts.get(newcomer) == 0 and overview["standings"])

    # AC-32.10: after a restart the board is the latest committed snapshot, not a replay.
    subprocess.run(["docker", "compose", "restart", "scoring-service"], cwd=ROOT, check=True, capture_output=True)
    check("scoring service ready after restart", wait_ready(SCORING))
    check("AC-32.10 the reloaded board is the latest committed snapshot", board() == still)
    page = urllib.request.urlopen(SCORING + "/console/board.html", timeout=10).read().decode()
    check("the shared board page is served", "GymArena standings" in page)

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps({"scope": "comparable rankings and shared board", "checks": checks},
                                                indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
