"""Authenticated encryption of stored face embeddings (face_references.encrypted_embedding).

Prototype construction from the standard library only: a SHA-256 HMAC keystream (counter mode)
with encrypt-then-MAC. The key lives in the recognition credentials, never in the database.
"""
import hashlib
import hmac
import secrets
import struct

from domain.models import EMBEDDING_SIZE, ReferenceTampered

FORMAT = f">{EMBEDDING_SIZE}f"
NONCE, TAG = 16, 32


class ReferenceCipher:
    def __init__(self, key: bytes):
        if len(key) != 32:
            raise ValueError("The reference key must be 32 bytes")
        self.enc_key = hmac.new(key, b"gymarena-reference-encryption", hashlib.sha256).digest()
        self.mac_key = hmac.new(key, b"gymarena-reference-integrity", hashlib.sha256).digest()

    def _stream(self, nonce: bytes, length: int) -> bytes:
        blocks = (hmac.new(self.enc_key, nonce + struct.pack(">I", i), hashlib.sha256).digest()
                  for i in range(-(-length // 32)))
        return b"".join(blocks)[:length]

    def seal(self, embedding: tuple[float, ...]) -> bytes:
        plain = struct.pack(FORMAT, *embedding)
        nonce = secrets.token_bytes(NONCE)
        cipher = bytes(a ^ b for a, b in zip(plain, self._stream(nonce, len(plain))))
        return nonce + cipher + hmac.new(self.mac_key, nonce + cipher, hashlib.sha256).digest()

    def open(self, sealed: bytes) -> tuple[float, ...]:
        nonce, cipher, tag = sealed[:NONCE], sealed[NONCE:-TAG], sealed[-TAG:]
        if not hmac.compare_digest(tag, hmac.new(self.mac_key, nonce + cipher, hashlib.sha256).digest()):
            raise ReferenceTampered
        plain = bytes(a ^ b for a, b in zip(cipher, self._stream(nonce, len(cipher))))
        return struct.unpack(FORMAT, plain)
