"""Tests for STORY-002: Token refresh (POST /auth/refresh).

Covers refresh token rotation, revocation, and expiry edge cases.
REQ-002
"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from src.modules.auth.models import ACCOUNT_STATUS_ACTIVE

pytestmark = pytest.mark.story("STORY-002")

LOGIN_URL = "/auth/login"
REGISTER_URL = "/auth/register"
CONFIRM_URL = "/auth/confirm-email"
REFRESH_URL = "/auth/refresh"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _unique_email() -> str:
    return f"refresh_{uuid4().hex[:8]}@example.com"


async def _create_authenticated_user(client, db_session) -> dict:
    """Register, confirm, and login a user. Returns login response data."""
    email = _unique_email()
    password = "SecurePass123!"
    payload = {
        "email": email,
        "username": f"user_{uuid4().hex[:8]}",
        "password": password,
        "full_name": "Refresh Test User",
    }
    reg = await client.post(REGISTER_URL, json=payload)
    assert reg.status_code == 201
    user_data = reg.json()

    from sqlalchemy import select
    from src.modules.auth.models import EmailConfirmationToken
    import uuid

    result = await db_session.execute(
        select(EmailConfirmationToken).where(
            EmailConfirmationToken.user_id == uuid.UUID(user_data["id"])
        )
    )
    token_row = result.scalar_one()
    confirm = await client.post(CONFIRM_URL, json={"token": token_row.token})
    assert confirm.status_code == 200

    login = await client.post(LOGIN_URL, json={"email": email, "password": password})
    assert login.status_code == 200
    return login.json()


# ---------------------------------------------------------------------------
# Happy path: refresh returns new tokens
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_refresh_valid_token_returns_200(client, db_session):
    """AC: JWT refresh token rotation — valid refresh returns new token pair.
    # REQ-002
    """
    tokens = await _create_authenticated_user(client, db_session)

    resp = await client.post(
        REFRESH_URL, json={"refresh_token": tokens["refresh_token"]}
    )

    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"
    assert isinstance(data["expires_in"], int)
    # New refresh token should be different (rotated)
    assert data["refresh_token"] != tokens["refresh_token"]


# ---------------------------------------------------------------------------
# Token rotation: old refresh token is revoked after use
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_refresh_token_rotation_revokes_old_token(client, db_session):
    """AC: Refresh token rotation — used token cannot be reused.
    # REQ-002
    """
    tokens = await _create_authenticated_user(client, db_session)
    old_refresh = tokens["refresh_token"]

    # First refresh succeeds
    resp1 = await client.post(REFRESH_URL, json={"refresh_token": old_refresh})
    assert resp1.status_code == 200

    # Second refresh with same token fails (revoked)
    resp2 = await client.post(REFRESH_URL, json={"refresh_token": old_refresh})
    assert resp2.status_code == 401
    assert resp2.json()["detail"]["error"]["code"] == "INVALID_REFRESH_TOKEN"


# ---------------------------------------------------------------------------
# Edge: invalid refresh token
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_refresh_invalid_token_returns_401(client):
    """Edge: Completely fabricated refresh token returns 401.
    # REQ-002
    """
    resp = await client.post(
        REFRESH_URL, json={"refresh_token": "totally-invalid-token-value"}
    )
    assert resp.status_code == 401
    assert resp.json()["detail"]["error"]["code"] == "INVALID_REFRESH_TOKEN"


# ---------------------------------------------------------------------------
# Edge: expired refresh token
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_refresh_expired_token_returns_401(client, db_session):
    """Edge: Expired refresh token returns 401.
    # REQ-002
    """
    from sqlalchemy import select
    from src.modules.auth.models import RefreshToken

    tokens = await _create_authenticated_user(client, db_session)

    # Manually expire the refresh token in DB
    result = await db_session.execute(select(RefreshToken))
    rt = result.scalars().first()
    rt.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    await db_session.commit()

    resp = await client.post(
        REFRESH_URL, json={"refresh_token": tokens["refresh_token"]}
    )
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Edge: missing refresh_token field
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_refresh_missing_token_returns_422(client):
    """Edge: Missing refresh_token field returns 422 validation error.
    # REQ-002
    """
    resp = await client.post(REFRESH_URL, json={})
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Edge: chained refresh works (new token from refresh can be refreshed again)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_refresh_chained_rotation_works(client, db_session):
    """AC: Refresh token can be used to get new tokens, and those new tokens
    can be refreshed again (chained rotation).
    # REQ-002
    """
    tokens = await _create_authenticated_user(client, db_session)

    # First refresh
    resp1 = await client.post(
        REFRESH_URL, json={"refresh_token": tokens["refresh_token"]}
    )
    assert resp1.status_code == 200
    new_tokens = resp1.json()

    # Second refresh with new token
    resp2 = await client.post(
        REFRESH_URL, json={"refresh_token": new_tokens["refresh_token"]}
    )
    assert resp2.status_code == 200
    final_tokens = resp2.json()
    assert final_tokens["refresh_token"] != new_tokens["refresh_token"]
