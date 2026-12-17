"""Face enrollment, withdrawal and identification rules (FR-11, FR-12).

The rules match the Java domain model (com.gymarena.recognition): enrollment needs explicit
agreement and a good-quality sample, withdrawal removes the stored reference, and a face only
suggests a profile when the match is confident; the member code always remains available.
"""
import math
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

MIN_QUALITY = 0.70
MIN_CONFIDENCE = 0.85
EMBEDDING_SIZE = 128


@dataclass(frozen=True)
class FaceSample:
    embedding: tuple[float, ...]
    quality: float

    def __post_init__(self):
        if len(self.embedding) != EMBEDDING_SIZE:
            raise ValueError("A face sample needs a 128-value embedding")
        if not 0 <= self.quality <= 1:
            raise ValueError("Sample quality must be between 0 and 1")


def similarity(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """Cosine similarity of two embeddings."""
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


@dataclass(frozen=True)
class Enrollment:
    member_id: UUID
    agreed_at: datetime
    withdrawn_at: datetime | None
    has_reference: bool

    @property
    def status(self) -> str:
        if self.withdrawn_at is not None:
            return "WITHDRAWN"
        return "ENROLLED" if self.has_reference else "AGREED"


@dataclass(frozen=True)
class StoredReference:
    reference_id: UUID
    member_id: UUID
    embedding: tuple[float, ...]


@dataclass(frozen=True)
class Suggestion:
    member_id: UUID
    confidence: float


def best_match(sample: FaceSample, references: list[StoredReference]) -> Suggestion | None:
    """FR-12: suggest the closest enrolled member only above the confidence threshold."""
    if sample.quality < MIN_QUALITY or not references:
        return None
    scored = max(((similarity(sample.embedding, r.embedding), r) for r in references), key=lambda pair: pair[0])
    confidence, reference = scored
    return Suggestion(reference.member_id, round(confidence, 3)) if confidence >= MIN_CONFIDENCE else None


class AgreementRequired(Exception):
    """Face enrollment needs the member's explicit agreement."""


class PoorSample(Exception):
    """The captured face sample is below the quality threshold."""


class NotEnrolled(Exception):
    """The member has no active face enrollment."""


class NotAuthorized(Exception):
    """The caller did not confirm a member session."""


class Forbidden(Exception):
    """The confirmed member may not change another member's enrollment."""


class ReferenceTampered(Exception):
    """A stored reference failed its integrity check."""
