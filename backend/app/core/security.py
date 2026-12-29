"""Password hashing (Argon2id) and JWT access tokens."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError

# Argon2id parameters tuned for a 16 GB development machine.
_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16)

# Hash used when the account does not exist, to keep login timing similar.
_DUMMY_HASH = _hasher.hash("procuremind-dummy-password-for-timing")

TOKEN_TYPE_ACCESS = "access"


def hash_password(plain_password: str) -> str:
    return _hasher.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return _hasher.verify(hashed_password, plain_password)
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Spend roughly the same time as a real verification (unknown account)."""
    try:
        _hasher.verify(_DUMMY_HASH, plain_password)
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        pass


def password_needs_rehash(hashed_password: str) -> bool:
    try:
        return _hasher.check_needs_rehash(hashed_password)
    except InvalidHashError:
        return True


@dataclass(frozen=True)
class TokenPayload:
    subject: uuid.UUID
    organization_id: uuid.UUID
    role: str
    token_id: str


def create_access_token(
    *,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
    role: str,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """Return ``(token, expires_in_seconds)``."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    ttl = expires_delta if expires_delta is not None else timedelta(minutes=settings.access_token_expire_minutes)
    expires_at = now + ttl
    claims = {
        "sub": str(user_id),
        "org": str(organization_id),
        "role": str(role),
        "type": TOKEN_TYPE_ACCESS,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": uuid.uuid4().hex,
    }
    token = jwt.encode(claims, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, max(0, int(ttl.total_seconds()))


def decode_access_token(token: str) -> TokenPayload:
    settings = get_settings()
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "iat", "sub", "type", "org"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Your session has expired. Please log in again.", code="token_expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid authentication token.", code="invalid_token") from exc

    if claims.get("type") != TOKEN_TYPE_ACCESS:
        raise AuthenticationError("Invalid authentication token.", code="invalid_token")

    try:
        subject = uuid.UUID(str(claims["sub"]))
        organization_id = uuid.UUID(str(claims["org"]))
    except (ValueError, TypeError, KeyError) as exc:
        raise AuthenticationError("Invalid authentication token.", code="invalid_token") from exc

    return TokenPayload(
        subject=subject,
        organization_id=organization_id,
        role=str(claims.get("role", "")),
        token_id=str(claims.get("jti", "")),
    )
