"""Request/response schemas for auth endpoints."""  # REQ-001, REQ-002

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


# --- Request Schemas ---

class UserRegisterRequest(BaseModel):
    """POST /auth/register request body."""
    email: EmailStr
    username: str = Field(..., min_length=3, max_length=100)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=1, max_length=255)


class EmailConfirmRequest(BaseModel):
    """POST /auth/confirm-email request body."""
    token: str


class UserLoginRequest(BaseModel):
    """POST /auth/login request body — contracts.md: UserLoginRequest."""  # REQ-002
    email: EmailStr
    password: str


class RefreshTokenRequest(BaseModel):
    """POST /auth/refresh request body."""  # REQ-002
    refresh_token: str


# --- Response Schemas ---

class UserResponse(BaseModel):
    """User response matching contracts.md User schema."""
    id: str
    email: str
    username: str
    full_name: str
    is_active: bool
    email_confirmed: bool
    created_at: str
    updated_at: str

    model_config = {"from_attributes": True}


class MessageResponse(BaseModel):
    """Generic message response."""
    message: str


class AuthTokenResponse(BaseModel):
    """POST /auth/login response — contracts.md: AuthTokenResponse."""  # REQ-002
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
