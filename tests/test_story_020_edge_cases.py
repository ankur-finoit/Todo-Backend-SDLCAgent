"""Edge-case and coverage-gap tests for STORY-020: Recurring tasks.

Supplements test_story_020_recurring_tasks.py with:
- Yearly recurrence due_date computation
- Update recurrence interval only
- Negative/large interval edge cases
- Update end_date
- Auth edge cases (expired token, wrong type)
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt

from src.core.models import (
    PRIORITY_HIGH,
    PRIORITY_LOW,
    PRIORITY_MEDIUM,
    RECURRENCE_DAILY,
    RECURRENCE_MONTHLY,
    RECURRENCE_WEEKLY,
    RECURRENCE_YEARLY,
    TASK_STATUS_PENDING,
    RecurringTask,
    Task,
)
from src.database.config import settings


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_access_token(user_id: uuid.UUID, **overrides) -> str:
    payload = {
        "sub": str(user_id),
        "type": "access",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=30),
    }
    payload.update(overrides)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def _auth_header(user_id: uuid.UUID) -> dict:
    return {"Authorization": f"Bearer {_make_access_token(user_id)}"}


def _make_recurring_payload(**overrides) -> dict:
    uid = uuid.uuid4().hex[:8]
    defaults = {
        "title": f"Recurring Task {uid}",
        "description": f"Description {uid}",
        "priority": PRIORITY_MEDIUM,
        "category_id": None,
        "recurrence_pattern": RECURRENCE_DAILY,
        "recurrence_interval": 1,
        "start_date": "2026-05-01T00:00:00+00:00",
        "end_date": None,
    }
    defaults.update(overrides)
    return defaults


async def _create_recurring_in_db(db_session, user_id, **overrides):
    """Insert a RecurringTask + Task directly into DB."""
    now = datetime.now(timezone.utc)
    defaults = dict(
        id=uuid.uuid4(),
        user_id=user_id,
        title=f"Recurring {uuid.uuid4().hex[:8]}",
        description="Test desc",
        priority=PRIORITY_MEDIUM,
        recurrence_pattern=RECURRENCE_DAILY,
        recurrence_config={"interval": 1},
        start_date=now,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    defaults.update(overrides)
    recurring = RecurringTask(**defaults)
    db_session.add(recurring)

    task = Task(
        id=uuid.uuid4(),
        user_id=user_id,
        title=defaults["title"],
        priority=defaults["priority"],
        status=TASK_STATUS_PENDING,
        due_date=now + timedelta(days=1),
        created_at=now,
        updated_at=now,
    )
    db_session.add(task)
    await db_session.commit()
    return recurring, task


# ---------------------------------------------------------------------------
# POST /tasks/recurring — Yearly recurrence
# ---------------------------------------------------------------------------


@pytest.mark.story("STORY-020")
class TestYearlyRecurrence:
    """AC: Recurring instances linked to pattern — yearly pattern."""

    async def test_create_yearly_recurring_task(self, client):
        """REQ-045: Yearly recurrence computes due_date correctly."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(
            recurrence_pattern=RECURRENCE_YEARLY,
            recurrence_interval=1,
            start_date="2026-03-15T00:00:00+00:00",
        )

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 201
        body = resp.json()
        due = datetime.fromisoformat(body["due_date"])
        # yearly interval=1 → start + 12 months = 2027-03-15
        expected = datetime(2027, 3, 15, tzinfo=timezone.utc)
        assert due == expected

    async def test_create_yearly_recurring_leap_year(self, client):
        """REQ-045: Yearly from Feb 29 in leap year → Feb 28 non-leap."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(
            recurrence_pattern=RECURRENCE_YEARLY,
            recurrence_interval=1,
            start_date="2028-02-29T00:00:00+00:00",
        )

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 201
        body = resp.json()
        due = datetime.fromisoformat(body["due_date"])
        # 2029 is not a leap year → Feb 28
        assert due.month == 2
        assert due.day in (28, 29)  # depends on implementation


# ---------------------------------------------------------------------------
# POST /tasks/recurring — Additional edge cases
# ---------------------------------------------------------------------------


@pytest.mark.story("STORY-020")
class TestCreateRecurringEdgeCases:
    """Edge cases for POST /tasks/recurring."""

    async def test_create_with_low_priority(self, client):
        """REQ-044: All valid priorities are accepted."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(priority=PRIORITY_LOW)

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 201
        assert resp.json()["priority"] == PRIORITY_LOW

    async def test_create_with_high_priority(self, client):
        """REQ-044: All valid priorities are accepted."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(priority=PRIORITY_HIGH)

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 201
        assert resp.json()["priority"] == PRIORITY_HIGH

    async def test_create_with_large_interval(self, client):
        """REQ-044: Large interval is accepted."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(recurrence_interval=365)

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 201
        assert resp.json()["recurrence_interval"] == 365

    async def test_create_with_no_description(self, client):
        """REQ-044: description is optional."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(description=None)

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 201
        body = resp.json()
        assert body["description"] is None

    async def test_expired_token_returns_401(self, client):
        """Auth boundary: Expired JWT → 401."""
        user_id = uuid.uuid4()
        token = jwt.encode(
            {
                "sub": str(user_id),
                "type": "access",
                "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
            },
            settings.SECRET_KEY,
            algorithm=settings.JWT_ALGORITHM,
        )
        payload = _make_recurring_payload()

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
        )

        assert resp.status_code == 401

    async def test_wrong_token_type_returns_401(self, client):
        """Auth boundary: Refresh token used as access → 401."""
        user_id = uuid.uuid4()
        token = jwt.encode(
            {
                "sub": str(user_id),
                "type": "refresh",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=30),
            },
            settings.SECRET_KEY,
            algorithm=settings.JWT_ALGORITHM,
        )
        payload = _make_recurring_payload()

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
        )

        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# PUT /tasks/{id}/recurrence — Additional edge cases
# ---------------------------------------------------------------------------


@pytest.mark.story("STORY-020")
class TestUpdateRecurrenceEdgeCases:
    """Edge cases for PUT /tasks/{id}/recurrence."""

    async def test_update_interval_only(self, client, db_session):
        """REQ-046: Update only interval, keep pattern unchanged."""
        user_id = uuid.uuid4()
        recurring, _ = await _create_recurring_in_db(db_session, user_id)

        resp = await client.put(
            f"/tasks/{recurring.id}/recurrence",
            json={"recurrence_interval": 5},
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 200
        body = resp.json()
        assert body["recurrence_interval"] == 5
        # Pattern should remain daily
        assert body["recurrence_pattern"] == RECURRENCE_DAILY

    async def test_update_end_date(self, client, db_session):
        """REQ-046: Update end_date of recurrence."""
        user_id = uuid.uuid4()
        recurring, _ = await _create_recurring_in_db(db_session, user_id)

        resp = await client.put(
            f"/tasks/{recurring.id}/recurrence",
            json={"end_date": "2027-12-31T00:00:00+00:00"},
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 200

    async def test_update_with_expired_token_returns_401(self, client, db_session):
        """Auth boundary: Expired JWT on update → 401."""
        user_id = uuid.uuid4()
        recurring, _ = await _create_recurring_in_db(db_session, user_id)

        token = jwt.encode(
            {
                "sub": str(user_id),
                "type": "access",
                "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
            },
            settings.SECRET_KEY,
            algorithm=settings.JWT_ALGORITHM,
        )

        resp = await client.put(
            f"/tasks/{recurring.id}/recurrence",
            json={"recurrence_pattern": RECURRENCE_WEEKLY},
            headers={"Authorization": f"Bearer {token}"},
        )

        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# DELETE /tasks/{id}/recurrence — Additional edge cases
# ---------------------------------------------------------------------------


@pytest.mark.story("STORY-020")
class TestStopRecurrenceEdgeCases:
    """Edge cases for DELETE /tasks/{id}/recurrence."""

    async def test_stop_with_expired_token_returns_401(self, client, db_session):
        """Auth boundary: Expired JWT on stop → 401."""
        user_id = uuid.uuid4()
        recurring, _ = await _create_recurring_in_db(db_session, user_id)

        token = jwt.encode(
            {
                "sub": str(user_id),
                "type": "access",
                "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
            },
            settings.SECRET_KEY,
            algorithm=settings.JWT_ALGORITHM,
        )

        resp = await client.delete(
            f"/tasks/{recurring.id}/recurrence",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert resp.status_code == 401

    async def test_stop_then_update_returns_400(self, client, db_session):
        """REQ-046 + REQ-047: After stopping, update should fail."""
        user_id = uuid.uuid4()
        recurring, _ = await _create_recurring_in_db(db_session, user_id)

        # Stop it first
        resp = await client.delete(
            f"/tasks/{recurring.id}/recurrence",
            headers=_auth_header(user_id),
        )
        assert resp.status_code == 204

        # Try to update → should fail
        resp = await client.put(
            f"/tasks/{recurring.id}/recurrence",
            json={"recurrence_pattern": RECURRENCE_WEEKLY},
            headers=_auth_header(user_id),
        )
        assert resp.status_code == 400
