"""Auth router — registration and email confirmation endpoints."""  # REQ-001

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.base import get_db
from src.modules.auth.schemas import (
    EmailConfirmRequest,
    MessageResponse,
    UserRegisterRequest,
    UserResponse,
)
from src.modules.auth.service import (
    AuthServiceError,
    confirm_email,
    register_user,
)

__all__ = ["router", "register_user_endpoint", "confirm_email_endpoint", "_error_body"]

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserResponse, status_code=201)  # REQ-001
async def register_user_endpoint(
    payload: UserRegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """Register a new user account."""
    try:
        return await register_user(db, payload)
    except AuthServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=_error_body(exc))


@router.post("/confirm-email", response_model=MessageResponse, status_code=200)  # REQ-001
async def confirm_email_endpoint(
    payload: EmailConfirmRequest,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Confirm email address with token."""
    try:
        message = await confirm_email(db, payload.token)
        return MessageResponse(message=message)
    except AuthServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=_error_body(exc))


def _error_body(exc: AuthServiceError) -> dict:
    """Build error response following architecture.md format."""
    return {
        "error": {
            "code": exc.code,
            "message": exc.message,
        }
    }
