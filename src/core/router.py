"""Task router — recurring task endpoints."""  # REQ-044, REQ-045, REQ-046, REQ-047

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.auth import get_current_user
from src.core.schemas import (
    RecurringTaskRequest,
    TaskResponse,
    UpdateRecurrenceRequest,
)
from src.core.service import (
    TaskServiceError,
    create_recurring_task,
    stop_recurrence,
    update_recurrence,
)
from src.database.base import get_db

__all__ = ["router"]

router = APIRouter(prefix="/tasks", tags=["tasks"])


def _error_body(exc: TaskServiceError) -> dict:
    """Build error response following architecture.md format."""
    return {
        "error": {
            "code": exc.code,
            "message": exc.message,
        }
    }


@router.post(
    "/recurring", response_model=TaskResponse, status_code=201
)  # REQ-044
async def create_recurring_task_endpoint(
    payload: RecurringTaskRequest,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user),
) -> TaskResponse:
    """Create a recurring task."""
    try:
        return await create_recurring_task(db, user_id, payload)
    except TaskServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code, detail=_error_body(exc)
        )


@router.put(
    "/{task_id}/recurrence",
    response_model=TaskResponse,
    status_code=200,
)  # REQ-046
async def update_recurrence_endpoint(
    task_id: uuid.UUID,
    payload: UpdateRecurrenceRequest,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user),
) -> TaskResponse:
    """Update recurrence settings for a recurring task."""
    try:
        return await update_recurrence(db, user_id, task_id, payload)
    except TaskServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code, detail=_error_body(exc)
        )


@router.delete(
    "/{task_id}/recurrence", status_code=204
)  # REQ-047
async def stop_recurrence_endpoint(
    task_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user),
) -> None:
    """Stop recurrence for a recurring task."""
    try:
        await stop_recurrence(db, user_id, task_id)
    except TaskServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code, detail=_error_body(exc)
        )
