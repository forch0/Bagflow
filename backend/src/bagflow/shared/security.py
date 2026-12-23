"""Token utilities: source credentials (Phase 1) and user JWT (used fully in Phase 3)."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt


def new_source_token() -> str:
    return "bf_src_" + secrets.token_urlsafe(32)


def new_refresh_token() -> str:
    return "bf_ref_" + secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def mint_access_token(*, user_id: UUID, org_id: UUID, roles: list[dict],
                      secret: str, alg: str, ttl_seconds: int) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user_id),
            "org": str(org_id),
            "roles": roles,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(seconds=ttl_seconds)).timestamp()),
        },
        secret,
        algorithm=alg,
    )


def decode_access_token(token: str, *, secret: str, alg: str) -> dict:
    return jwt.decode(token, secret, algorithms=[alg])
