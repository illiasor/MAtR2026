"""Паролі (Argon2), access JWT і opaque refresh-токени."""

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import settings

_ph = PasswordHasher()
DUMMY_HASH = _ph.hash("sunsub-dummy-password")

def hash_password(password: str) -> str:
    return _ph.hash(password)

def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False

def create_access_token(
    *, user_id: uuid.UUID, email: str, role: str, session_id: uuid.UUID, full_name: str = ""
) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.access_token_ttl_minutes)
    payload = {
        "sub": str(user_id),
        "email": email,
        "full_name": full_name,
        "role": role,
        "sid": str(session_id),
        "jti": uuid.uuid4().hex,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, expires_at

def decode_access_token(token: str) -> dict:
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["exp", "iat", "sub", "jti"]},
    )

def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()

def new_refresh_secret() -> tuple[str, str]:
    secret = secrets.token_urlsafe(48)
    return secret, _sha256(secret)

def build_refresh_token(session_id: uuid.UUID, secret: str) -> str:
    return f"{session_id}.{secret}"

def parse_refresh_token(token: str) -> tuple[uuid.UUID, str]:
    try:
        sid, secret = token.split(".", 1)
        return uuid.UUID(sid), secret
    except (ValueError, AttributeError) as exc:
        raise ValueError("malformed refresh token") from exc

def refresh_secret_matches(stored_hash: str, secret: str) -> bool:
    return hmac.compare_digest(stored_hash, _sha256(secret))
