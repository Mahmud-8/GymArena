"""Member Management session introspection: recognition-service never keeps its own login."""
import json
import urllib.error
import urllib.request
from uuid import UUID

from domain.models import NotAuthorized

COOKIE = "gymarena_member"


class MemberServiceUnavailable(Exception):
    """Member Management did not answer, so the caller's identity could not be confirmed."""


class MemberSessionIntrospection:
    """Asks member-service which member a kiosk confirmation token belongs to."""

    def __init__(self, base_url: str, opener=urllib.request.urlopen):
        self.base_url, self.opener = base_url.rstrip("/"), opener

    def confirmed_member(self, token: str) -> UUID:
        if not token or any(c in token for c in ";\r\n "):
            raise NotAuthorized
        request = urllib.request.Request(self.base_url + "/api/member-session", headers={"Cookie": f"{COOKIE}={token}"})
        try:
            with self.opener(request, timeout=4) as response:
                return UUID(json.loads(response.read())["member"]["member_id"])
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise NotAuthorized from error
            raise MemberServiceUnavailable from error
        except (OSError, ValueError, KeyError) as error:
            raise MemberServiceUnavailable from error
