"""Auth service — registration and email confirmation logic."""  # REQ-001

import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.config import settings
from src.modules.auth.models import (
    ACCOUNT_STATUS_ACTIVE,
    ACCOUNT_STATUS_PENDING,
    EmailConfirmationToken,
    User,
)
from src.modules.auth.schemas import UserRegisterRequest, UserResponse

logger = logging.getLogger(__name__)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# --- Constants ---
CONFIRMATION_TOKEN_LENGTH = 64


class AuthServiceError(Exception):
    """Base error for auth service."""

    def __init__(self, message: str, code: str, status_code: int = 400):
        self.message = message
        self.code = code
        self.status_code = status_code
        super().__init__(message)


class DuplicateEmailError(AuthServiceError):
    def __init__(self) -> None:
        super().__init__(
            message="A user with this email already exists",
            code="DUPLICATE_EMAIL",
            status_code=409,
        )


class DuplicateUsernameError(AuthServiceError):
    def __init__(self) -> None:
        super().__init__(
            message="A user with this username already exists",
            code="DUPLICATE_USERNAME",
            status_code=409,
        )


class InvalidTokenError(AuthServiceError):
    def __init__(self, reason: str = "Invalid or expired confirmation token") -> None:
        super().__init__(
            message=reason,
            code="INVALID_TOKEN",
            status_code=400,
        )


def _hash_password(password: str) -> str:
    """Hash a plain-text password using bcrypt."""
    return pwd_context.hash(password)


def _build_user_response(user: User) -> UserResponse:
    """Pure function: convert User ORM model to UserResponse schema."""
    return UserResponse(
        id=str(user.id),
        email=user.email,
        username=user.username,
        full_name=user.full_name or "",
        is_active=user.account_status == ACCOUNT_STATUS_ACTIVE,
        email_confirmed=user.is_email_confirmed,
        created_at=user.created_at.isoformat(),
        updated_at=user.updated_at.isoformat(),
    )


async def register_user(
    db: AsyncSession, payload: UserRegisterRequest
) -> UserResponse:
    """Register a new user account with pending status.

    Creates the user, generates an email confirmation token,
    and triggers a confirmation email (logged for now).
    """  # REQ-001
    # Check duplicate email
    existing_email = await db.execute(
        select(User).where(User.email == payload.email)
    )
    if existing_email.scalar_one_or_none() is not None:
        raise DuplicateEmailError()

    # Check duplicate username
    existing_username = await db.execute(
        select(User).where(User.username == payload.username)
    )
    if existing_username.scalar_one_or_none() is not None:
        raise DuplicateUsernameError()

    # Create user
    user = User(
        id=uuid.uuid4(),
        email=payload.email,
        username=payload.username,
        password_hash=_hash_password(payload.password),
        full_name=payload.full_name,
        account_status=ACCOUNT_STATUS_PENDING,
        is_email_confirmed=False,
    )
    db.add(user)
    await db.flush()

    # Generate confirmation token
    token = _generate_confirmation_token()
    confirmation = EmailConfirmationToken(
        id=uuid.uuid4(),
        token=token,
        user_id=user.id,
        expires_at=datetime.now(timezone.utc)
        + timedelta(hours=settings.EMAIL_CONFIRMATION_EXPIRE_HOURS),
    )
    db.add(confirmation)
    await db.flush()

    # Send confirmation email (notification service integration)
    _send_confirmation_email(user.email, token)

    return _build_user_response(user)


async def confirm_email(db: AsyncSession, token: str) -> str:
    """Validate a confirmation token and activate the user account."""  # REQ-001
    now = datetime.now(timezone.utc)

    result = await db.execute(
        select(EmailConfirmationToken).where(
            EmailConfirmationToken.token == token
        )
    )
    confirmation = result.scalar_one_or_none()

    if confirmation is None:
        raise InvalidTokenError()

    if confirmation.used_at is not None:
        raise InvalidTokenError("Confirmation token has already been used")

    if confirmation.expires_at < now:
        raise InvalidTokenError("Confirmation token has expired")

    # Mark token as used
    confirmation.used_at = now
    confirmation.updated_at = now

    # Activate user
    user_result = await db.execute(
        select(User).where(User.id == confirmation.user_id)
    )
    user = user_result.scalar_one_or_none()
    if user is None:
        raise InvalidTokenError("User not found")

    user.is_email_confirmed = True
    user.email_confirmed_at = now
    user.account_status = ACCOUNT_STATUS_ACTIVE
    user.updated_at = now

    await db.flush()
    return "Email confirmed successfully"


def _generate_confirmation_token() -> str:
    """Generate a cryptographically secure confirmation token."""
    return secrets.token_urlsafe(CONFIRMATION_TOKEN_LENGTH)


def _send_confirmation_email(email: str, token: str) -> None:
    """Send confirmation email via notification service.

    Currently logs the token — a real implementation would integrate
    with an email/notification service.
    """
    logger.info(
        "Confirmation email queued for %s (token: %s...)",
        email,
        token[:8],
    )
