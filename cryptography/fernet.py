"""Minimal Fernet-compatible fallback used on limited hosting.

This is not a drop-in security replacement for real cryptography.Fernet.
It provides reversible encoding with integrity check so the app can run
when binary dependencies are unavailable.
"""

import base64
import hashlib
import hmac
import os


class InvalidToken(Exception):
    pass


class Fernet:
    def __init__(self, key):
        if isinstance(key, str):
            key = key.encode("ascii")
        self._key = base64.urlsafe_b64decode(key)

    def _keystream(self, nonce, length):
        out = bytearray()
        counter = 0
        while len(out) < length:
            block = hashlib.sha256(self._key + nonce + counter.to_bytes(4, "big")).digest()
            out.extend(block)
            counter += 1
        return bytes(out[:length])

    def encrypt(self, data):
        if isinstance(data, str):
            data = data.encode("utf-8")
        nonce = os.urandom(16)
        stream = self._keystream(nonce, len(data))
        cipher = bytes(a ^ b for a, b in zip(data, stream))
        mac = hmac.new(self._key, nonce + cipher, hashlib.sha256).digest()
        return base64.urlsafe_b64encode(nonce + cipher + mac)

    def decrypt(self, token):
        if isinstance(token, str):
            token = token.encode("ascii")
        try:
            raw = base64.urlsafe_b64decode(token)
        except Exception as exc:
            raise InvalidToken(str(exc))
        if len(raw) < 48:
            raise InvalidToken("token too short")
        nonce = raw[:16]
        mac = raw[-32:]
        cipher = raw[16:-32]
        expected = hmac.new(self._key, nonce + cipher, hashlib.sha256).digest()
        if not hmac.compare_digest(mac, expected):
            raise InvalidToken("signature mismatch")
        stream = self._keystream(nonce, len(cipher))
        return bytes(a ^ b for a, b in zip(cipher, stream))

