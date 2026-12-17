"""Member Management adapters: the registration feed (feed-only key) and the staff check for managers."""
import json
import urllib.error
import urllib.request
from pathlib import Path


class MembersUnavailable(Exception):
    """Member Management did not answer, so access could not be confirmed."""


class HttpRegistrationFeed:
    def __init__(self, base_url: str, key: str, opener=urllib.request.urlopen):
        self.base_url, self.key, self.opener = base_url.rstrip("/"), key, opener

    @classmethod
    def from_file(cls, base_url: str, key_file: str | None):
        """None when no feed key is configured: the shared board then shows members once they are scored."""
        if not key_file or not Path(key_file).is_file():
            return None
        return cls(base_url, Path(key_file).read_text(encoding="ascii").strip())

    def events(self, after: int, limit: int) -> dict:
        request = urllib.request.Request(f"{self.base_url}/api/member-registrations?after={after}&limit={limit}",
                                         headers={"X-Feed-Key": self.key, "Accept": "application/json"})
        try:
            with self.opener(request, timeout=4) as response:
                return json.loads(response.read())
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise MembersUnavailable from error


class HttpStaffCheck:
    """AC-32.3: Member Management confirms the manager's staff key; Scoring keeps no copy of it."""

    def __init__(self, base_url: str, opener=urllib.request.urlopen):
        self.base_url, self.opener = base_url.rstrip("/"), opener

    def is_staff(self, key: str) -> bool:
        request = urllib.request.Request(f"{self.base_url}/api/member-registrations?limit=1",
                                         headers={"X-Staff-Key": key, "Accept": "application/json"})
        try:
            with self.opener(request, timeout=4) as response:
                return response.status == 200
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                return False
            raise MembersUnavailable from error
        except (urllib.error.URLError, OSError) as error:
            raise MembersUnavailable from error
