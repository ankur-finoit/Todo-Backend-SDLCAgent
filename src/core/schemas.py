"""Request/response schemas for task endpoints."""  # REQ-044, REQ-045, REQ-046

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


# --- Request Schemas ---


class RecurringTaskRequest(BaseModel):
    """POST /tasks/recurring request body — contracts.md."""  # REQ-044
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    priority: str = Field(..., min_length=1, max_length=20)
    category_id: Optional[str] = None
    recurrence_pattern: str = Field(..., min_length=1, max_length=20)
    recurrence_interval: int = Field(..., ge=1)
    start_date: str  # ISO 8601 date string
    end_date: Optional[str] = None


class UpdateRecurrenceRequest(BaseModel):
    """PUT /tasks/{id}/recurrence request body."""  # REQ-046
    recurrence_pattern: Optional[str] = None
    recurrence_interval: Optional[int] = Field(None, ge=1)
    start_date: Optional[str] = None
    end_date: Optional[str] = None


# --- Response Schemas ---


class TaskResponse(BaseModel):
    """Task response matching contracts.md Task schema."""  # REQ-044
    id: str
    title: str
    description: Optional[str] = None
    status: str
    priority: str
    due_date: Optional[str] = None
    category_id: Optional[str] = None
    tag_ids: list[str] = []
    user_id: str
    is_recurring: bool
    recurrence_pattern: Optional[str] = None
    recurrence_interval: Optional[int] = None
    created_at: str
    updated_at: str

    model_config = {"from_attributes": True}


class MessageResponse(BaseModel):
    """Generic message response."""
    message: str
