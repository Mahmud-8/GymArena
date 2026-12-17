"""IRecognition slice: face agreement and enrollment, withdrawal (US-22) and identification."""
import os
from datetime import datetime
from pathlib import Path
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from gymarena_runtime import create_app
from gymarena_runtime.app import DatabaseSettings
from application.recognition import RecognitionService
from domain.models import AgreementRequired, Forbidden, NotAuthorized, NotEnrolled, PoorSample, ReferenceTampered
from infrastructure.camera import SimulatedCamera
from infrastructure.cipher import ReferenceCipher
from infrastructure.clients import MemberServiceUnavailable, MemberSessionIntrospection
from infrastructure.repository import SqlRecognitionStore

CONFIG = {
    "folder": "recognition-service", "name": "Face Recognition Management", "interface": "IRecognition",
    "requirements": "FR-11, FR-12", "tables": ["face_enrollments", "face_references", "identity_contexts"],
    "views": [], "dependencies": {"IMemberProfile": "http://member-service:8000"}, "external_interfaces": ["ICameraFeed"],
    "implemented_operations": ["status", "enroll", "withdraw", "identify"],
}


class EnrollmentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agreed: bool
    sample_label: str = Field(min_length=1, max_length=80)


class IdentificationBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample_label: str = Field(min_length=1, max_length=80)


class EnrollmentView(BaseModel):
    member_id: UUID
    status: str
    agreed_at: datetime | None
    withdrawn_at: datetime | None


class IdentificationView(BaseModel):
    suggested: bool
    member_id: UUID | None
    confidence: float | None


def enrollment_view(member_id, enrollment) -> dict:
    if enrollment is None:
        return {"member_id": member_id, "status": "NOT_ENROLLED", "agreed_at": None, "withdrawn_at": None}
    return {"member_id": member_id, "status": enrollment.status, "agreed_at": enrollment.agreed_at,
            "withdrawn_at": enrollment.withdrawn_at}


def bearer(authorization: str | None) -> str:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise NotAuthorized
    return token


class RecognitionApi:
    def __init__(self, recognition: RecognitionService):
        self.router = router = APIRouter(prefix="/api/recognition", tags=["face recognition"])
        Auth = Annotated[str | None, Header(description="Bearer <member confirmation token>")]

        @router.get("/enrollments/{member_id}", response_model=EnrollmentView)
        def status(member_id: UUID, authorization: Auth = None):
            return enrollment_view(member_id, recognition.status(bearer(authorization), member_id))

        @router.post("/enrollments/{member_id}", response_model=EnrollmentView)
        def enroll(member_id: UUID, body: EnrollmentBody, authorization: Auth = None):
            return enrollment_view(member_id, recognition.enroll(bearer(authorization), member_id, body.agreed,
                                                                 body.sample_label))

        @router.delete("/enrollments/{member_id}", response_model=EnrollmentView)
        def withdraw(member_id: UUID, authorization: Auth = None):
            return enrollment_view(member_id, recognition.withdraw(bearer(authorization), member_id))

        @router.post("/identifications", response_model=IdentificationView)
        def identify(body: IdentificationBody):
            suggestion = recognition.identify(body.sample_label)
            if suggestion is None:
                return {"suggested": False, "member_id": None, "confidence": None}
            return {"suggested": True, "member_id": suggestion.member_id, "confidence": suggestion.confidence}


def reference_key() -> bytes:
    path = Path(os.environ.get("RECOGNITION_REFERENCE_KEY_FILE", "/credentials/reference_key"))
    return bytes.fromhex(path.read_text(encoding="ascii").strip())


store = SqlRecognitionStore(DatabaseSettings.from_environment(), ReferenceCipher(reference_key()))
service = RecognitionService(
    store, MemberSessionIntrospection(os.environ.get("MEMBER_URL", CONFIG["dependencies"]["IMemberProfile"])),
    SimulatedCamera())
app = create_app(CONFIG)
app.include_router(RecognitionApi(service).router)

ERRORS = {
    NotAuthorized: (401, "Confirm your member session to manage face recognition."),
    Forbidden: (403, "This session cannot change another member's face enrollment."),
    NotEnrolled: (404, "There is no active face enrollment to withdraw."),
    AgreementRequired: (422, "Face enrollment needs your explicit agreement."),
    PoorSample: (422, "The face sample was not clear enough. Face the camera in good light and try again."),
    ReferenceTampered: (500, "A stored face reference failed its integrity check."),
    MemberServiceUnavailable: (503, "Member Management did not answer; nothing was changed. Please retry."),
}

for error_type, (code, detail) in ERRORS.items():
    def handler(_request, _error, code=code, detail=detail):
        return JSONResponse(status_code=code, content={"detail": detail})
    app.add_exception_handler(error_type, handler)


@app.exception_handler(psycopg.Error)
async def unavailable_database(_request, _error):
    return JSONResponse(status_code=503, content={"detail": "Face recognition data is temporarily unavailable; please retry."})
