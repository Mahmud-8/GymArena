"""Score Management adapter: the approved history that drives adaptation."""
import json
import urllib.error
import urllib.request
from uuid import UUID

from domain.models import Result


class ScoringUnavailable(Exception):
    """Score Management did not answer, so no adapted challenge was assigned."""


class HttpApprovedHistory:
    def __init__(self, base_url: str, opener=urllib.request.urlopen):
        self.base_url, self.opener = base_url.rstrip("/"), opener

    def results(self, member_id, exercise):
        url = f"{self.base_url}/api/scoring/members/{member_id}/history?exercise={exercise}&limit=10"
        try:
            with self.opener(url, timeout=4) as response:
                rows = json.loads(response.read())
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise ScoringUnavailable from error
        return [Result(UUID(r["session_id"]), r["status"], r["challenge_level"], r["reached_target"]) for r in rows]
