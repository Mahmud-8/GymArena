"""IRecognition use cases: agree and enroll (US-21), withdraw (US-22) and identify (FR-12)."""
from datetime import datetime, timezone
from typing import Callable, Protocol
from uuid import UUID

from domain.models import (
    MIN_QUALITY, AgreementRequired, Enrollment, FaceSample, Forbidden, NotEnrolled, PoorSample, StoredReference,
    Suggestion, best_match,
)


class IRecognitionStore(Protocol):
    def enrollment(self, member_id: UUID) -> Enrollment | None: ...
    def save_reference(self, member_id: UUID, embedding: tuple[float, ...], quality: float, at: datetime) -> Enrollment: ...
    def withdraw(self, member_id: UUID, at: datetime) -> Enrollment | None: ...
    def references(self) -> list[StoredReference]: ...


class IMemberAccess(Protocol):
    def confirmed_member(self, token: str) -> UUID: ...


class ICameraFrames(Protocol):
    def capture_face(self, label: str) -> FaceSample: ...


class RecognitionService:
    def __init__(self, store: IRecognitionStore, members: IMemberAccess, camera: ICameraFrames,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.store, self.members, self.camera, self.clock = store, members, camera, clock

    def _authorize(self, token: str, member_id: UUID):
        """AC-22.3: only the confirmed member may change their own enrollment."""
        if self.members.confirmed_member(token) != member_id:
            raise Forbidden

    def status(self, token: str, member_id: UUID) -> Enrollment | None:
        self._authorize(token, member_id)
        return self.store.enrollment(member_id)

    def enroll(self, token: str, member_id: UUID, agreed: bool, label: str) -> Enrollment:
        self._authorize(token, member_id)
        if not agreed:
            raise AgreementRequired
        sample = self.camera.capture_face(label)
        if sample.quality < MIN_QUALITY:
            raise PoorSample
        return self.store.save_reference(member_id, sample.embedding, sample.quality, self.clock())

    def withdraw(self, token: str, member_id: UUID) -> Enrollment:
        """AC-22.1: the stored reference is removed and its identity contexts are revoked."""
        self._authorize(token, member_id)
        enrollment = self.store.withdraw(member_id, self.clock())
        if enrollment is None:
            raise NotEnrolled
        return enrollment

    def identify(self, label: str) -> Suggestion | None:
        """FR-12: suggest a profile only from active references; withdrawn members are never suggested."""
        return best_match(self.camera.capture_face(label), self.store.references())
