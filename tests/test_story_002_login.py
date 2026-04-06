"""Tests for STORY-002: User login (POST /auth/login).

Covers SC-005, SC-006, SC-007 and edge cases for the login endpoint.
REQ-002
"""

from uuid import uuid4

import pytest

from src.modules.auth.models import ACCOUNT_STATUS_ACTIVE

pytestmark = pytest.mark.story("STORY-002")

LOGIN_URL = "/auth/login"
REGISTER_URL = "/auth/register"
CONFIRM_URL = "/auth/confirm-email"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _unique_email() -> str:
    return f"login_{uuid4().hex[:8]}@example.com"


async def _register_and_confirm(client, db_session, email: str, password: str) -> dict:
    """Register a user and confirm their email so they can log in."""
    payload = {
        "email": email,
        "username": f"user_{uuid4().hex[:8]}",
        "password": password,
        "full_name": "Test User",
    }
    resp = await client.post(REGISTER_URL, json=payload)
    assert resp.status_code == 201, resp.text
    user_data = resp.json()

    # Fetch the confirmation token directly from DB
    from sqlalchemy import select
    from src.modules.auth.models import EmailConfirmationToken, User
    import uuid

    user_id = uuid.UUID(user_data["id"])
    result = await db_session.execute(
        select(EmailConfirmationToken).where(
            EmailConfirmationToken.user_id == user_id
        )
    )
    token_row = result.scalar_one()

    confirm_resp = await client.post(CONFIRM_URL, json={"token": token_row.token})
    assert confirm_resp.status_code == 200, confirm_resp.text

    return user_data


# ---------------------------------------------------------------------------
# SC-005: Valid credentials → 200 with JWT token
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sc_005_login_valid_credentials_returns_200(client, db_session):
    """SC-005: Given registered user with valid credentials,
    When POST /auth/login is called,
    Then should return 200 with JWT token and user details.
    # REQ-002
    """
    email = _unique_email()
    password = "SecurePass123!"
    await _register_and_confirm(client, db_session, email, password)

    resp = await client.post(LOGIN_URL, json={"email": email, "password": password})

    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"
    assert isinstance(data["expires_in"], int)
    assert data["expires_in"] > 0


# ---------------------------------------------------------------------------
# SC-006: Invalid credentials → 401
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sc_006_login_invalid_password_returns_401(client, db_session):
    """SC-006: Given user with invalid credentials,
    When POST /auth/login is called,
    Then should return 401 with authentication error message.
    # REQ-002
    """
    email = _unique_email()
    await _register_and_confirm(client, db_session, email, "SecurePass123!")

    resp = await client.post(LOGIN_URL, json={"email": email, "password": "WrongPass999!"})

    assert resp.status_code == 401
    data = resp.json()
    assert "error" in data["detail"]
    assert data["detail"]["error"]["code"] == "INVALID_CREDENTIALS"


# ---------------------------------------------------------------------------
# SC-007: Successful login returns JWT token
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sc_007_login_returns_jwt_token_structure(client, db_session):
    """SC-007: Given registered user with correct email and password,
    When they attempt to login,
    Then should authenticate successfully and return JWT token.
    # REQ-002
    """
    email = _unique_email()
    password = "SecurePass123!"
    await _register_and_confirm(client, db_session, email, password)

    resp = await client.post(LOGIN_URL, json={"email": email, "password": password})

    assert resp.status_code == 200
    data = resp.json()
    # Verify JWT structure — access_token should be a dot-separated JWT
    parts = data["access_token"].split(".")
    assert len(parts) == 3, "access_token should be a valid JWT with 3 parts"
    assert len(data["refresh_token"]) > 20, "refresh_token should be a long random string"


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_login_nonexistent_email_returns_401(client):
    """Edge: Non-existent email returns 401, not 404 (no user enumeration).
    # REQ-002
    """
    resp = await client.post(
        LOGIN_URL,
        json={"email": f"noone_{uuid4().hex[:8]}@example.com", "password": "Anything123!"},
    )
    assert resp.status_code == 401
    assert resp.json()["detail"]["error"]["code"] == "INVALID_CREDENTIALS"


@pytest.mark.asyncio
async def test_login_unconfirmed_email_returns_401(client):
    """Edge: Unconfirmed user cannot log in.
    # REQ-002
    """
    email = _unique_email()
    payload = {
        "email": email,
        "username": f"user_{uuid4().hex[:8]}",
        "password": "SecurePass123!",
        "full_name": "Unconfirmed User",
    }
    resp = await client.post(REGISTER_URL, json=payload)
    assert resp.status_code == 201

    resp = await client.post(LOGIN_URL, json={"email": email, "password": "SecurePass123!"})
    assert resp.status_code == 401
    assert resp.json()["detail"]["error"]["code"] == "EMAIL_NOT_CONFIRMED"


@pytest.mark.asyncio
async def test_login_missing_email_returns_422(client):
    """Edge: Missing email field returns 422 validation error.
    # REQ-002
    """
    resp = await client.post(LOGIN_URL, json={"password": "SomePass123!"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_login_missing_password_returns_422(client):
    """Edge: Missing password field returns 422 validation error.
    # REQ-002
    """
    resp = await client.post(LOGIN_URL, json={"email": "user@example.com"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_login_invalid_email_format_returns_422(client):
    """Edge: Invalid email format returns 422 validation error.
    # REQ-002
    """
    resp = await client.post(LOGIN_URL, json={"email": "not-an-email", "password": "Pass123!"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_login_updates_last_login_at(client, db_session):
    """AC: Successful login updates user's last_login_at timestamp.
    # REQ-002
    """
    from sqlalchemy import select
    from src.modules.auth.models import User
    import uuid

    email = _unique_email()
    password = "SecurePass123!"
    user_data = await _register_and_confirm(client, db_session, email, password)

    resp = await client.post(LOGIN_URL, json={"email": email, "password": password})
    assert resp.status_code == 200

    # Verify last_login_at was set
    db_session.expire_all()
    result = await db_session.execute(
        select(User).where(User.id == uuid.UUID(user_data["id"]))
    )
    user = result.scalar_one()
    assert user.last_login_at is not None
