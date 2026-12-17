# Face recognition: agreement and withdrawal

This slice implements US-22/GYM-46 (FR-11.3) in `services/recognition-service`. It also adds the enrollment and identification steps that withdrawal needs (FR-11.1, FR-12). The rules match the Java domain model in `domain-java/src/main/java/com/gymarena/recognition`.

## Flow

1. The member opens their profile at the kiosk with their member code. The kiosk is served by member-service.
2. **Enroll.** The member ticks the agreement and selects **Look at the camera and enroll**. Member-service checks the session and the CSRF token, then forwards the request with the member's confirmation token.
3. **Identity check.** Recognition-service asks member-service whom that token belongs to (`GET /api/member-session`). It changes only that member's own enrollment, so it keeps no second login.
4. **Face check-in.** On the welcome screen, **Enrolled your face?** captures a face. A confident match (cosine similarity of at least 0.85, quality of at least 0.70) only suggests the first name. The member still confirms with their code.
5. **Withdraw (AC-22.1).** In one transaction this revokes the member's identity contexts, deletes the stored reference and records `withdrawn_at`. Later checks never suggest that member.
6. **Member code (AC-22.2).** The member code keeps working without restoring enrollment.
7. **Authorization (AC-22.3).**
   - Another member's session is refused at member-service (403).
   - A forged token or no token is refused at recognition-service (401).
   - Either way, the enrollment stays unchanged.

## Prototype limits

- **Camera.** The kiosk has no camera, so `SimulatedCamera` stands in for the YuNet/SFace pipeline. Each face label (the kiosk uses the member ID) gives a stable 128-value embedding with per-capture noise, and a `blurry:` label gives a poor sample.
- **Encryption.** References are encrypted with a stdlib construction: an HMAC-SHA256 keystream with encrypt-then-MAC. A production build should use a vetted AEAD such as AES-GCM.

## API

| Service | Method/path | Behavior |
| --- | --- | --- |
| member-service | GET/POST/DELETE `/api/members/{id}/face-enrollment` | The kiosk gateway. POST and DELETE need the confirmed member's own session and the CSRF token. Staff sessions are refused. |
| member-service | POST `/api/face-identifications` | Returns `{suggested, first_name}` and never a session. |
| recognition-service | GET/POST/DELETE `/api/recognition/enrollments/{id}` | Requires `Authorization: Bearer <member confirmation token>`. Returns 401 without a valid session, 403 for another member, 404 when there is no active enrollment to withdraw, and 422 without agreement or for a poor sample. |
| recognition-service | POST `/api/recognition/identifications` | Returns the suggested member ID and confidence, or no suggestion. |

## Checks

- `tests/unit/test_recognition_service.py`: TC-REC-10 to TC-REC-20.
- `tests/unit/test_member_service.py`: TC-MBR-31 to TC-MBR-35 cover the kiosk gateway.
- `tests/smoke_recognition.py`: runs against the Compose stack through the kiosk API.
