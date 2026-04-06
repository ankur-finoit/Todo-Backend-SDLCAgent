"""Auth service — login and token management logic."""  # REQ-002

import hashlib
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from jose import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.config import settings
from src.modules.auth.models import (
    ACCOUNT_STATUS_ACTIVE,
    RefreshToken,
    User,
)
from src.modules.auth.schemas import AuthTokenResponse
from src.modules.auth.service_errors import (
    AccountNotConfirmedError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
)

logger = logging.getLogger(__name__)

# --- Constants ---  # REQ-002
REFRESH_TOKEN_BYTE_LENGTH = 64
REFRESH_TOKEN_EXPIRE_DAYS = 7
ACCESS_TOKEN_EXPIRE_SECONDS = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60


def _verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain-text password against a bcrypt hash."""  # REQ-002
    from src.modules.auth.service import pwd_context

    return pwd_context.verify(plain_password, hashed_password)


def _create_access_token(user_id: str) -> str:
    """Create a JWT access token for the given user."""  # REQ-002
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload = {
        "sub": user_id,
        "exp": expire,
        "type": "access",
    }
    return jwt.encode(
        payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM
    )


def _hash_refresh_token(token: str) -> str:
    """Hash a refresh token for secure storage."""  # REQ-002
    return hashlib.sha256(token.encode()).hexdigest()


async def _create_refresh_token(
    db: AsyncSession, user_id: uuid.UUID
) -> str:
    """Generate and persist a new refresh token."""  # REQ-002
    raw_token = secrets.token_urlsafe(REFRESH_TOKEN_BYTE_LENGTH)
    token_hash = _hash_refresh_token(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(
        days=REFRESH_TOKEN_EXPIRE_DAYS
    )

    refresh_token = RefreshToken(
        id=uuid.uuid4(),
        token_hash=token_hash,
        user_id=user_id,
        expires_at=expires_at,
    )
    db.add(refresh_token)
    await db.flush()
    return raw_token


def _build_auth_response(
    access_token: str, refresh_token: str
) -> AuthTokenResponse:
    """Pure function: build AuthTokenResponse from tokens."""  # REQ-002
    return AuthTokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=ACCESS_TOKEN_EXPIRE_SECONDS,
    )


async def login_user(
    db: AsyncSession, email: str, password: str
) -> AuthTokenResponse:
    """Authenticate user and return JWT tokens.

    Validates credentials, checks email confirmation, updates
    last_login_at, and generates access + refresh tokens.
    """  # REQ-002
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is None or not _verify_password(password, user.password_hash):
        raise InvalidCredentialsError()

    if not user.is_email_confirmed:
        raise AccountNotConfirmedError()

    if user.account_status != ACCOUNT_STATUS_ACTIVE:
        raise InvalidCredentialsError()

    # Update last login timestamp
    now = datetime.now(timezone.utc)
    user.last_login_at = now
    user.updated_at = now
    await db.flush()

    # Generate tokens
    access_token = _create_access_token(str(user.id))
    refresh_token = await _create_refresh_token(db, user.id)

    return _build_auth_response(access_token, refresh_token)


async def refresh_access_token(
    db: AsyncSession, raw_refresh_token: str
) -> AuthTokenResponse:
    """Rotate refresh token and issue new access token.

    Validates the existing refresh token, revokes it,
    and issues a new token pair (refresh token rotation).
    """  # REQ-002
    token_hash = _hash_refresh_token(raw_refresh_token)
    now = datetime.now(timezone.utc)

    result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.token_hash == token_hash
        )
    )
    stored_token = result.scalar_one_or_none()

    if stored_token is None:
        raise InvalidRefreshTokenError()

    if stored_token.revoked_at is not None:
        raise InvalidRefreshTokenError("Refresh token has been revoked")

    if stored_token.expires_at < now:
        raise InvalidRefreshTokenError("Refresh token has expired")

    # Revoke the old refresh token (rotation)
    stored_token.revoked_at = now
    stored_token.updated_at = now
    await db.flush()

    # Issue new token pair
    access_token = _create_access_token(str(stored_token.user_id))
    new_refresh_token = await _create_refresh_token(
        db, stored_token.user_id
    )

    return _build_auth_response(access_token, new_refresh_token)
