"""Pydantic schemas: the JSON contract shared with the backend routes and frontend.

Timestamps are ISO-8601 UTC. ``toxicity_score`` and ``model_version`` are
``null`` for exempted senders.
"""

from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.database.constants import Action, LogEvent, MessageStatus, ReviewStatus, Severity


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- Users -------------------------------------------------------------------
class UserOut(_ORM):
    id: int
    email: str
    display_name: Optional[str] = None
    role: str
    gmail_connected: bool
    created_at: datetime


# ---- Contact preferences -----------------------------------------------------
class PreferenceIn(BaseModel):
    sender_email: str = Field(..., min_length=3, max_length=320)
    display_name: Optional[str] = Field(None, max_length=200)
    detection_enabled: bool = True

    @field_validator("sender_email")
    @classmethod
    def _valid_email(cls, v: str) -> str:
        from backend.database.crud import normalize_email

        return normalize_email(v)


class PreferenceOut(_ORM):
    id: int
    sender_email: str
    display_name: Optional[str] = None
    detection_enabled: bool
    created_at: datetime
    updated_at: datetime


class PreferencesUpdate(BaseModel):
    """Body for ``PUT /preferences``: full replacement of the user's list."""

    preferences: List[PreferenceIn]


# ---- Messages ----------------------------------------------------------------
class IncomingMessage(BaseModel):
    """What the Gmail service hands to the moderation pipeline (body is never persisted)."""

    gmail_message_id: str
    sender: str  # raw From header, e.g. 'Alice <alice@example.com>'
    subject: Optional[str] = None
    body: str = ""
    thread_id: Optional[str] = None
    received_at: Optional[datetime] = None


class MessageOut(_ORM):
    id: int
    gmail_message_id: str
    sender_email: str
    sender_name: Optional[str] = None
    subject: Optional[str] = None
    snippet: Optional[str] = None
    received_at: Optional[datetime] = None
    processed_at: datetime
    exempted: bool
    toxicity_score: Optional[float] = None
    model_version: Optional[str] = None
    severity: Severity
    action: Action
    status: MessageStatus


class DashboardCounts(BaseModel):
    processed: int = 0
    safe: int = 0
    warned: int = 0
    flagged: int = 0
    restricted: int = 0
    exempted: int = 0


class WarningDecisionIn(BaseModel):
    allow: bool  # True = Allow/View, False = Hide/Cancel


# ---- Review ------------------------------------------------------------------
class ReviewDecisionIn(BaseModel):
    decision: ReviewStatus
    note: Optional[str] = Field(None, max_length=2000)

    @field_validator("decision")
    @classmethod
    def _not_pending(cls, v: ReviewStatus) -> ReviewStatus:
        if v == ReviewStatus.PENDING:
            raise ValueError("decision must be 'approved' or 'rejected'")
        return v


class ReviewItemOut(_ORM):
    id: int
    status: ReviewStatus
    reviewer_id: Optional[int] = None
    decision_note: Optional[str] = None
    created_at: datetime
    decided_at: Optional[datetime] = None
    message: MessageOut


# ---- Logs --------------------------------------------------------------------
class ModerationLogOut(_ORM):
    id: int
    message_id: Optional[int] = None
    gmail_message_id: Optional[str] = None
    event: LogEvent
    toxicity_score: Optional[float] = None
    model_version: Optional[str] = None
    severity: Optional[Severity] = None
    action: Optional[Action] = None
    actor_id: Optional[int] = None
    details: Optional[str] = None
    created_at: datetime


# ---- Errors ------------------------------------------------------------------
class ErrorOut(BaseModel):
    error: str
    detail: Optional[str] = None
    extra: Optional[Dict] = None
