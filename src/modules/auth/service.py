"""Auth service — registration, email confirmation, login, and token logic."""  # REQ-001, REQ-002

import hashlib
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from jose import jwt
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.config import settings
from src.modules.auth.models import (
    ACCOUNT_STATUS_ACTIVE,
    ACCOUNT_STATUS_PENDING,
    EmailConfirmationToken,
    RefreshToken,
    User,
)
from src.modules.auth.schemas import (
    AuthTokenResponse,
    UserRegisterRequest,
    UserResponse,
)

logger = logging.getLogger(__name__)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# --- Constants ---
CONFIRMATION_TOKEN_LENGTH = 64
REFRESH_TOKEN_EXPIRE_DAYS = 7  # REQ-002
ACCESS_TOKEN_EXPIRE_SECONDS = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60  # REQ-002


# ---------------------------------------------------------------------------
# Error classes
# ---------------------------------------------------------------------------

class AuthServiceError(Exception):
    """Base error for auth service."""

    def __init__(self, message: str, code: str, status_code: int = 400):
        self.message = message
        self.code = code
        self.status_code = status_code
        super().__init__(message)


class DuplicateEmailError(AuthServiceError):
    def __init__(self) -> None:
        super().__init__("A user with this email already exists", "DUPLICATE_EMAIL", 409)


class DuplicateUsernameError(AuthServiceError):
    def __init__(self) -> None:
        super().__init__("A user with this username already exists", "DUPLICATE_USERNAME", 409)


class InvalidTokenError(AuthServiceError):
    def __init__(self, reason: str = "Invalid or expired confirmation token") -> None:
        super().__init__(reason, "INVALID_TOKEN", 400)


class InvalidCredentialsError(AuthServiceError):
    """Raised when login credentials are invalid."""  # REQ-002
    def __init__(self) -> None:
        super().__init__("Invalid email or password", "INVALID_CREDENTIALS", 401)


class AccountNotConfirmedError(AuthServiceError):
    """Raised when user email is not confirmed."""  # REQ-002
    def __init__(self) -> None:
        super().__init__("Email address has not been confirmed", "EMAIL_NOT_CONFIRMED", 401)


class InvalidRefreshTokenError(AuthServiceError):
    """Raised when refresh token is invalid or expired."""  # REQ-002
    def __init__(self, reason: str = "Invalid or expired refresh token") -> None:
        super().__init__(reason, "INVALID_REFRESH_TOKEN", 401)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _hash_password(password: str) -> str:
    return pwd_context.hash(password)


def _verify_password(plain: str, hashed: str) -> bool:  # REQ-002
    return pwd_context.verify(plain, hashed)


def _build_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=str(user.id), email=user.email, username=user.username,
        full_name=user.full_name or "",
        is_active=user.account_status == ACCOUNT_STATUS_ACTIVE,
        email_confirmed=user.is_email_confirmed,
        created_at=user.created_at.isoformat(),
        updated_at=user.updated_at.isoformat(),
    )


def _create_access_token(user_id: str) -> str:  # REQ-002
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": user_id, "exp": expire, "type": "access"}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def _hash_refresh_token(token: str) -> str:  # REQ-002
    return hashlib.sha256(token.encode()).hexdigest()


def _build_auth_response(access: str, refresh: str) -> AuthTokenResponse:  # REQ-002
    return AuthTokenResponse(
        access_token=access, refresh_token=refresh,
        token_type="bearer", expires_in=ACCESS_TOKEN_EXPIRE_SECONDS,
    )


def _generate_confirmation_token() -> str:
    return secrets.token_urlsafe(CONFIRMATION_TOKEN_LENGTH)


def _send_confirmation_email(email: str, token: str) -> None:
    logger.info("Confirmation email queued for %s (token: %s...)", email, token[:8])


async def _create_refresh_token(db: AsyncSession, user_id: uuid.UUID) -> str:  # REQ-002
    raw_token = secrets.token_urlsafe(CONFIRMATION_TOKEN_LENGTH)
    rt = RefreshToken(
        id=uuid.uuid4(), token_hash=_hash_refresh_token(raw_token),
        user_id=user_id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(rt)
    await db.flush()
    return raw_token


# ---------------------------------------------------------------------------
# Public service functions — registration (REQ-001)
# ---------------------------------------------------------------------------

async def register_user(db: AsyncSession, payload: UserRegisterRequest) -> UserResponse:
    """Register a new user account with pending status."""  # REQ-001
    existing = await db.execute(select(User).where(User.email == payload.email))
    if existing.scalar_one_or_none() is not None:
        raise DuplicateEmailError()

    existing_u = await db.execute(select(User).where(User.username == payload.username))
    if existing_u.scalar_one_or_none() is not None:
        raise DuplicateUsernameError()

    user = User(
        id=uuid.uuid4(), email=payload.email, username=payload.username,
        password_hash=_hash_password(payload.password), full_name=payload.full_name,
        account_status=ACCOUNT_STATUS_PENDING, is_email_confirmed=False,
    )
    db.add(user)
    await db.flush()

    token = _generate_confirmation_token()
    confirmation = EmailConfirmationToken(
        id=uuid.uuid4(), token=token, user_id=user.id,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=settings.EMAIL_CONFIRMATION_EXPIRE_HOURS),
    )
    db.add(confirmation)
    await db.flush()
    _send_confirmation_email(user.email, token)
    return _build_user_response(user)


async def confirm_email(db: AsyncSession, token: str) -> str:
    """Validate a confirmation token and activate the user account."""  # REQ-001
    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(EmailConfirmationToken).where(EmailConfirmationToken.token == token)
    )
    confirmation = result.scalar_one_or_none()
    if confirmation is None:
        raise InvalidTokenError()
    if confirmation.used_at is not None:
        raise InvalidTokenError("Confirmation token has already been used")
    if confirmation.expires_at < now:
        raise InvalidTokenError("Confirmation token has expired")

    confirmation.used_at = now
    confirmation.updated_at = now

    user_result = await db.execute(select(User).where(User.id == confirmation.user_id))
    user = user_result.scalar_one_or_none()
    if user is None:
        raise InvalidTokenError("User not found")

    user.is_email_confirmed = True
    user.email_confirmed_at = now
    user.account_status = ACCOUNT_STATUS_ACTIVE
    user.updated_at = now
    await db.flush()
    return "Email confirmed successfully"


# ---------------------------------------------------------------------------
# Public service functions — login & refresh (REQ-002)
# ---------------------------------------------------------------------------

async def login_user(db: AsyncSession, email: str, password: str) -> AuthTokenResponse:
    """Authenticate user and return JWT tokens."""  # REQ-002
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is None or not _verify_password(password, user.password_hash):
        raise InvalidCredentialsError()
    if not user.is_email_confirmed:
        raise AccountNotConfirmedError()
    if user.account_status != ACCOUNT_STATUS_ACTIVE:
        raise InvalidCredentialsError()

    now = datetime.now(timezone.utc)
    user.last_login_at = now
    user.updated_at = now
    await db.flush()

    access = _create_access_token(str(user.id))
    refresh = await _create_refresh_token(db, user.id)
    return _build_auth_response(access, refresh)


async def refresh_access_token(db: AsyncSession, raw_refresh_token: str) -> AuthTokenResponse:
    """Rotate refresh token and issue new access + refresh token pair."""  # REQ-002
    token_hash = _hash_refresh_token(raw_refresh_token)
    now = datetime.now(timezone.utc)

    result = await db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    stored = result.scalar_one_or_none()
    if stored is None:
        raise InvalidRefreshTokenError()
    if stored.revoked_at is not None:
        raise InvalidRefreshTokenError("Refresh token has been revoked")
    if stored.expires_at < now:
        raise InvalidRefreshTokenError("Refresh token has expired")

    stored.revoked_at = now
    stored.updated_at = now
    await db.flush()

    access = _create_access_token(str(stored.user_id))
    refresh = await _create_refresh_token(db, stored.user_id)
    return _build_auth_response(access, refresh)
