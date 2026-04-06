"""Tests for STORY-001: User registration endpoint POST /auth/register.

Covers SC-001 through SC-004 and invariants from test_intents.md.
Traces to REQ-001 acceptance criteria.
"""

import pytest
from uuid import uuid4

from tests.conftest import make_register_payload

pytestmark = pytest.mark.story("STORY-001")


# ---------------------------------------------------------------------------
# SC-001: Valid registration returns 201 with user ID and email
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_sc_001_register_valid_user_returns_201(client):
    """SC-001 / REQ-001: POST /auth/register with valid data returns 201."""
    payload = make_register_payload()

    response = await client.post("/auth/register", json=payload)

    assert response.status_code == 201
    body = response.json()
    assert "id" in body
    assert body["email"] == payload["email"]
    assert body["username"] == payload["username"]
    assert body["full_name"] == payload["full_name"]


# ---------------------------------------------------------------------------
# SC-002: Invalid email format returns 422 (FastAPI/Pydantic validation)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_sc_002_register_invalid_email_returns_422(client):
    """SC-002 / REQ-001: POST /auth/register with bad email returns 422."""
    payload = make_register_payload(email="not-an-email")

    response = await client.post("/auth/register", json=payload)

    assert response.status_code == 422


# ---------------------------------------------------------------------------
# SC-003: Duplicate email returns 409
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_sc_003_register_duplicate_email_returns_409(client):
    """SC-003 / REQ-001: POST /auth/register with existing email returns 409."""
    payload = make_register_payload()

    # First registration succeeds
    resp1 = await client.post("/auth/register", json=payload)
    assert resp1.status_code == 201

    # Second registration with same email => 409
    payload2 = make_register_payload(email=payload["email"])
    resp2 = await client.post("/auth/register", json=payload2)
    assert resp2.status_code == 409
    body = resp2.json()
    assert body["detail"]["error"]["code"] == "DUPLICATE_EMAIL"


# ---------------------------------------------------------------------------
# SC-004: Successful registration returns full user details
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_sc_004_register_returns_user_details(client):
    """SC-004 / REQ-001: Registration creates account and returns user details."""
    payload = make_register_payload()

    response = await client.post("/auth/register", json=payload)

    assert response.status_code == 201
    body = response.json()
    # Response must match User schema from contracts.md
    assert body["is_active"] is False  # pending status
    assert body["email_confirmed"] is False
    assert "created_at" in body
    assert "updated_at" in body


# ---------------------------------------------------------------------------
# Invariant: Duplicate username returns 409
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_register_duplicate_username_returns_409(client):
    """Invariant: usernames must be unique. REQ-001."""
    payload1 = make_register_payload()
    resp1 = await client.post("/auth/register", json=payload1)
    assert resp1.status_code == 201

    payload2 = make_register_payload(username=payload1["username"])
    resp2 = await client.post("/auth/register", json=payload2)
    assert resp2.status_code == 409
    assert resp2.json()["detail"]["error"]["code"] == "DUPLICATE_USERNAME"


# ---------------------------------------------------------------------------
# Invariant: Passwords are hashed (not stored in response)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_register_password_not_in_response(client):
    """Invariant: password must not appear in the response body. REQ-001."""
    payload = make_register_payload()
    response = await client.post("/auth/register", json=payload)
    assert response.status_code == 201
    body = response.json()
    assert "password" not in body
    assert "password_hash" not in body


# ---------------------------------------------------------------------------
# Edge case: Missing required fields returns 422
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
@pytest.mark.parametrize("missing_field", ["email", "username", "password", "full_name"])
async def test_register_missing_field_returns_422(client, missing_field):
    """Edge: missing required field returns 422. REQ-001."""
    payload = make_register_payload()
    del payload[missing_field]

    response = await client.post("/auth/register", json=payload)
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Edge case: Password too short returns 422
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_register_short_password_returns_422(client):
    """Edge: password below min_length returns 422. REQ-001."""
    payload = make_register_payload(password="short")

    response = await client.post("/auth/register", json=payload)
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Edge case: Username too short returns 422
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_register_short_username_returns_422(client):
    """Edge: username below min_length returns 422. REQ-001."""
    payload = make_register_payload(username="ab")

    response = await client.post("/auth/register", json=payload)
    assert response.status_code == 422
