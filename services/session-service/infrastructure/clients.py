"""HTTP adapters for IChallenge, IExerciseTracking and IScoring."""
import json
import urllib.error
import urllib.request
from uuid import UUID

from application.sessions import ScoringUnavailable, TrackingSnapshot
from domain.models import RuleSnapshot


class DependencyUnavailable(Exception):
    def __init__(self, service: str):
        super().__init__(service)
        self.service = service


class DependencyRefused(Exception):
    """The other service answered with a business refusal; its status and message are passed on."""

    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


class _Http:
    name = "service"

    def __init__(self, base_url: str, opener=urllib.request.urlopen):
        self.base_url, self.opener = base_url.rstrip("/"), opener

    def call(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base_url + path, data=data, method=method,
                                         headers={"Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self.opener(request, timeout=4) as response:
                return json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            if error.code >= 500:
                raise DependencyUnavailable(self.name) from error
            try:
                detail = json.loads(error.read() or b"{}").get("detail", "")
            except ValueError:
                detail = ""
            raise DependencyRefused(error.code, f"{self.name}: {detail}".strip(": ")) from error
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise DependencyUnavailable(self.name) from error


class HttpChallenge(_Http):
    name = "Challenge Management"

    def next_challenge(self, member_id: UUID, exercise: str):
        """The member's next approved, adapted challenge; it is copied into the session as its rule snapshot."""
        body = self.call("POST", f"/api/challenges/members/{member_id}/next", {"exercise": exercise})
        r = body["rule"]
        return UUID(body["assignment_id"]), RuleSnapshot(
            UUID(r["rule_version_id"]), r["exercise"], r["level"], r["target_repetitions"], r["active_limit_ms"],
            r["reward_points"], r["timeout_deduction"], r["winner_rule"])


class HttpTracking(_Http):
    name = "Exercise Tracking"

    def assign(self, session_id, position, member_id, exercise):
        self.call("POST", f"/api/tracking/sessions/{session_id}/participants",
                  {"position": position, "member_id": str(member_id), "exercise": exercise})

    def snapshot(self, session_id) -> TrackingSnapshot:
        body = self.call("GET", f"/api/tracking/sessions/{session_id}")
        people = body["participants"]
        return TrackingSnapshot(body["all_reliable"], {p["position"]: p["accepted_count"] for p in people},
                                tuple(p["position"] for p in people if not p["reliable"]))

    def pause(self, session_id):
        self.call("POST", f"/api/tracking/sessions/{session_id}/pause")

    def resume(self, session_id):
        self.call("POST", f"/api/tracking/sessions/{session_id}/resume")


class HttpScoring(_Http):
    name = "Score Management"

    def record(self, outcome: dict) -> dict:
        """Any failure leaves the outcome queued (scored=false) instead of undoing the closed session."""
        try:
            return self.call("POST", "/api/scoring/outcomes", outcome)
        except (DependencyUnavailable, DependencyRefused) as error:
            raise ScoringUnavailable from error
