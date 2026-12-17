"""Membership and renewal rules (FR-03, FR-04), independent of HTTP and PostgreSQL.

The rules match the Java domain model (com.gymarena.membership): a renewal moves the expiry
date forward, is recorded once, and publishes one ordered renewal event.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

WHATSAPP = re.compile(r"\+[1-9]\d{7,14}")


def normalize_whatsapp(value: str) -> str:
    """E.164 form, for example +201001234567."""
    compact = re.sub(r"[\s()-]", "", value)
    if not WHATSAPP.fullmatch(compact):
        raise ValueError("Enter the WhatsApp number in international form, for example +201001234567.")
    return compact


@dataclass(frozen=True)
class Membership:
    member_id: UUID
    start_date: date
    expiry_date: date
    whatsapp_number: str
    version: int = 1
    updated_at: datetime | None = None

    def __post_init__(self):
        if self.expiry_date < self.start_date:
            raise ValueError("The expiry date cannot be before the start date.")
        object.__setattr__(self, "whatsapp_number", normalize_whatsapp(self.whatsapp_number))

    def same_terms(self, other: "Membership") -> bool:
        return (self.start_date, self.expiry_date, self.whatsapp_number) == (
            other.start_date, other.expiry_date, other.whatsapp_number)

    def status(self, today: date) -> str:
        return "ACTIVE" if today <= self.expiry_date else "EXPIRED"


@dataclass(frozen=True)
class Renewal:
    """A staff request to move one membership's expiry date forward."""
    renewal_id: UUID
    member_id: UUID
    previous_expiry: date
    revised_expiry: date
    recorded_by: UUID

    def __post_init__(self):
        if self.revised_expiry <= self.previous_expiry:
            raise ValueError("The revised expiry date must be after the current expiry date.")


@dataclass(frozen=True)
class RenewalEvent:
    """One entry of the ordered renewal feed that Notification Management consumes."""
    sequence: int
    event_id: UUID
    renewal_id: UUID
    member_id: UUID
    previous_expiry: date
    revised_expiry: date


class MembershipConflict(Exception):
    """A membership already exists for this member with different terms."""


class MembershipNotFound(Exception):
    """No membership is recorded for this member."""


class StaleRenewal(Exception):
    """The membership's expiry changed since the renewal was prepared."""


class RenewalConflict(Exception):
    """The renewal ID was already used for a different renewal."""
