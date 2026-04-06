"""Tests for STORY-001: Email confirmation endpoint POST /auth/confirm-email.

Covers acceptance criteria for email confirmation flow.
Traces to REQ-001.
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select

from src.modules.auth.models import (
    ACCOUNT_STATUS_ACTIVE,
    ACCOUNT_STATUS_PENDING,
    EmailConfirmationToken,
    User,
)
from tests.conftest import make_register_payload

pytestmark = pytest.mark.story("STORY-001")


async def _register_user(client) -> tuple[dict, str]:
    """Helper: register a user and return (response_body, email)."""
    payload = make_register_payload()
    resp = await client.post("/auth/register", json=payload)
    assert resp.status_code == 201
    return resp.json(), payload["email"]


async def _get_confirmation_token(db_session, user_id: str) -> str:
    """Helper: fetch the confirmation token from DB for a registered user."""
    result = await db_session.execute(
        select(EmailConfirmationToken).where(
            EmailConfirmationToken.user_id == uuid.UUID(user_id)
        )
    )
    token_row = result.scalar_one()
    return token_row.token


# ---------------------------------------------------------------------------
# AC: User can confirm email to activate account
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_confirm_email_activates_account(client, db_session):
    """AC: confirm email with valid token returns 200 and activates account. REQ-001."""
    user_body, _ = await _register_user(client)
    token = await _get_confirmation_token(db_session, user_body["id"])

    response = await client.post("/auth/confirm-email", json={"token": token})

    assert response.status_code == 200
    body = response.json()
    assert "message" in body
    assert "confirm" in body["message"].lower() or "success" in body["message"].lower()

    # Verify user is now active in DB
    user_result = await db_session.execute(
        select(User).where(User.id == uuid.UUID(user_body["id"]))
    )
    user = user_result.scalar_one()
    assert user.is_email_confirmed is True
    assert user.account_status == ACCOUNT_STATUS_ACTIVE


# ---------------------------------------------------------------------------
# Edge: Invalid token returns 400
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_confirm_email_invalid_token_returns_400(client):
    """Edge: non-existent token returns 400. REQ-001."""
    response = await client.post(
        "/auth/confirm-email", json={"token": "totally-invalid-token"}
    )
    assert response.status_code == 400
    body = response.json()
    assert body["detail"]["error"]["code"] == "INVALID_TOKEN"


# ---------------------------------------------------------------------------
# Edge: Already-used token returns 400
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_confirm_email_used_token_returns_400(client, db_session):
    """Edge: reusing a token returns 400. REQ-001."""
    user_body, _ = await _register_user(client)
    token = await _get_confirmation_token(db_session, user_body["id"])

    # First confirmation succeeds
    resp1 = await client.post("/auth/confirm-email", json={"token": token})
    assert resp1.status_code == 200

    # Second confirmation with same token fails
    resp2 = await client.post("/auth/confirm-email", json={"token": token})
    assert resp2.status_code == 400
    assert resp2.json()["detail"]["error"]["code"] == "INVALID_TOKEN"


# ---------------------------------------------------------------------------
# Edge: Expired token returns 400
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_confirm_email_expired_token_returns_400(client, db_session):
    """Edge: expired token returns 400. REQ-001."""
    user_body, _ = await _register_user(client)
    token = await _get_confirmation_token(db_session, user_body["id"])

    # Manually expire the token in DB
    result = await db_session.execute(
        select(EmailConfirmationToken).where(
            EmailConfirmationToken.user_id == uuid.UUID(user_body["id"])
        )
    )
    token_row = result.scalar_one()
    token_row.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    await db_session.commit()

    response = await client.post("/auth/confirm-email", json={"token": token})
    assert response.status_code == 400
    assert response.json()["detail"]["error"]["code"] == "INVALID_TOKEN"


# ---------------------------------------------------------------------------
# Edge: Missing token field returns 422
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_confirm_email_missing_token_returns_422(client):
    """Edge: missing token field returns 422. REQ-001."""
    response = await client.post("/auth/confirm-email", json={})
    assert response.status_code == 422
