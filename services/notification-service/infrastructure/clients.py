"""HTTP adapters to Membership and Score Management, and the WhatsApp gateway adapter.

Services talk only through each other's APIs, never through another service's database.
"""
import json
import logging
import urllib.error
import urllib.request
from datetime import date, datetime
from uuid import UUID, uuid4

from domain.models import ApprovedSummary, CurrentMembership, DependencyUnavailable, MessageSendFailed, RenewalEvent

log = logging.getLogger("gymarena.notification")


def get_json(url: str, timeout: float = 4):
    """GET a JSON document; None for 404, DependencyUnavailable for anything else that fails."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise DependencyUnavailable from error
    except (OSError, ValueError) as error:
        raise DependencyUnavailable from error


class HttpMembershipReader:
    def __init__(self, base_url: str, fetch=get_json):
        self.base_url, self.fetch = base_url.rstrip("/"), fetch

    def current(self, member_id):
        data = self.fetch(f"{self.base_url}/api/memberships/{member_id}")
        if data is None:
            return None
        return CurrentMembership(UUID(data["member_id"]), date.fromisoformat(data["expiry_date"]),
                                 data["whatsapp_number"])

    def renewals(self, after, limit):
        data = self.fetch(f"{self.base_url}/api/membership-renewals?after={after}&limit={limit}") or {"events": []}
        return [RenewalEvent(e["sequence"], UUID(e["member_id"]), date.fromisoformat(e["previous_expiry"]),
                             date.fromisoformat(e["revised_expiry"])) for e in data["events"]]


class HttpApprovedActivityReader:
    """Reads Score Management's summary of approved results; 404 means no approved session."""

    def __init__(self, base_url: str, fetch=get_json):
        self.base_url, self.fetch = base_url.rstrip("/"), fetch

    def approved_summary(self, member_id):
        data = self.fetch(f"{self.base_url}/api/scoring/members/{member_id}/approved-summary")
        if not data or not data.get("approved_sessions"):
            return None
        return ApprovedSummary(member_id, data["approved_sessions"], data["total_points"], data["wins"],
                               UUID(data["last_result_id"]), datetime.fromisoformat(data["last_session_at"]))


class LoggingWhatsAppGateway:
    """Prototype IWhatsAppGateway: records the submission instead of calling the WhatsApp Cloud API.

    The real adapter needs a WhatsApp Business account and approved templates; this one keeps the same
    contract (a provider message ID on acceptance, MessageSendFailed on refusal).
    """

    def __init__(self, refuse_prefix: str = "+999"):
        self.refuse_prefix = refuse_prefix

    def send(self, number: str, text: str) -> str:
        if number.startswith(self.refuse_prefix):
            raise MessageSendFailed
        provider_id = f"wamid.demo-{uuid4().hex[:16]}"
        log.info("WhatsApp submission %s to %s***", provider_id, number[:5])
        return provider_id
