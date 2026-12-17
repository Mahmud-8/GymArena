"""Prototype ICameraFrames adapter.

The kiosk has no camera in the prototype. Each simulated face label (the kiosk uses the
member's own ID) maps to a stable 128-value embedding, and every capture adds small noise,
like two photos of the same person. A label starting with "blurry:" gives a poor-quality sample.
"""
import hashlib
import random
import secrets

from domain.models import EMBEDDING_SIZE, FaceSample

NOISE = 0.15


class SimulatedCamera:
    def capture_face(self, label: str) -> FaceSample:
        blurry = label.startswith("blurry:")
        face = label.removeprefix("blurry:")
        identity = random.Random(hashlib.sha256(face.encode("utf-8")).digest())   # same face, same base
        noise = random.Random(secrets.token_bytes(16))                              # each capture differs
        embedding = tuple(identity.gauss(0, 1) + noise.gauss(0, NOISE) for _ in range(EMBEDDING_SIZE))
        return FaceSample(embedding, 0.42 if blurry else 0.93)
