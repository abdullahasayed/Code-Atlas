"""Stateless token auth for the Orbit API.

Tokens are `user:issued_at:signature` where the signature is an HMAC-SHA256
over `user:issued_at` with the server secret. No session table needed: the
server can verify any token it issued by recomputing the signature.
"""
from __future__ import annotations

import hashlib
import hmac
import time

TOKEN_TTL_SECONDS = 60 * 60 * 24 * 7   # tokens live one week


class AuthError(PermissionError):
    """Raised for missing, malformed, expired, or forged tokens."""


class TokenAuth:
    """Issues and verifies HMAC-signed bearer tokens."""

    def __init__(self, secret: str):
        if not secret or len(secret) < 8:
            raise ValueError("auth secret must be at least 8 characters")
        self._key = secret.encode("utf-8")

    def _sign(self, payload: str) -> str:
        return hmac.new(self._key, payload.encode("utf-8"),
                        hashlib.sha256).hexdigest()

    def issue(self, user: str) -> str:
        """Create a token for `user`, stamped with the current time."""
        if ":" in user:
            raise ValueError("user name must not contain ':'")
        payload = f"{user}:{int(time.time())}"
        return f"{payload}:{self._sign(payload)}"

    def verify(self, token: str) -> str:
        """Return the user name inside a valid token; raise AuthError otherwise."""
        parts = token.split(":")
        if len(parts) != 3:
            raise AuthError("malformed token")
        user, issued_at, signature = parts
        expected = self._sign(f"{user}:{issued_at}")
        # constant-time compare defeats timing attacks on the signature
        if not hmac.compare_digest(signature, expected):
            raise AuthError("bad signature")
        try:
            age = time.time() - int(issued_at)
        except ValueError:
            raise AuthError("malformed timestamp")
        if age > TOKEN_TTL_SECONDS:
            raise AuthError("token expired")
        return user
