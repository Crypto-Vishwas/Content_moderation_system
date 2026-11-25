"""SQLAlchemy ORM models: users, contact_preferences, messages, moderation_logs, review_queue.

Data minimisation: the full e-mail body is never stored. ``messages.snippet``
keeps at most ``SNIPPET_MAX_CHARS`` characters so the UI can show context;
set ``STORE_SNIPPETS=false`` to store none.
"""

from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database.connection import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    display_name: Mapped[Optional[str]] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="user")
    gmail_connected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_history_id: Mapped[Optional[str]] = mapped_column(String(64))  # Gmail sync cursor
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    preferences: Mapped[List["ContactPreference"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    messages: Mapped[List["Message"]] = relationship(back_populates="user", cascade="all, delete-orphan")

    __table_args__ = (CheckConstraint("role IN ('user','moderator')", name="ck_users_role"),)


class OAuthToken(Base):
    """Google OAuth credentials for one user. Lives only in the local DB (git-ignored)."""

    __tablename__ = "oauth_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    token_json: Mapped[str] = mapped_column(Text, nullable=False)  # google.oauth2.credentials JSON
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class ContactPreference(Base):
    """Per-user, per-sender setting. ``detection_enabled = False`` means the sender is exempt."""

    __tablename__ = "contact_preferences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    sender_email: Mapped[str] = mapped_column(String(320), nullable=False)  # stored lower-cased
    display_name: Mapped[Optional[str]] = mapped_column(String(200))
    detection_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user: Mapped[User] = relationship(back_populates="preferences")

    __table_args__ = (UniqueConstraint("user_id", "sender_email", name="uq_pref_user_sender"),)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    gmail_message_id: Mapped[str] = mapped_column(String(128), nullable=False)
    thread_id: Mapped[Optional[str]] = mapped_column(String(128))
    sender_email: Mapped[str] = mapped_column(String(320), nullable=False)
    sender_name: Mapped[Optional[str]] = mapped_column(String(200))
    subject: Mapped[Optional[str]] = mapped_column(String(500))
    snippet: Mapped[Optional[str]] = mapped_column(String(300))
    received_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    exempted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    toxicity_score: Mapped[Optional[float]] = mapped_column(Float)  # NULL when exempted
    model_version: Mapped[Optional[str]] = mapped_column(String(64))  # NULL when exempted
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user: Mapped[User] = relationship(back_populates="messages")
    review: Mapped[Optional["ReviewItem"]] = relationship(back_populates="message", uselist=False, cascade="all, delete-orphan")
    logs: Mapped[List["ModerationLog"]] = relationship(back_populates="message", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("user_id", "gmail_message_id", name="uq_message_user_gmail_id"),
        CheckConstraint("toxicity_score IS NULL OR (toxicity_score >= 0 AND toxicity_score <= 1)", name="ck_score_range"),
        CheckConstraint("(exempted = 1 AND toxicity_score IS NULL) OR exempted = 0", name="ck_exempt_null_score"),
        Index("ix_messages_user_status", "user_id", "status"),
        Index("ix_messages_user_processed", "user_id", "processed_at"),
    )


class ModerationLog(Base):
    """Append-only audit trail of every moderation event."""

    __tablename__ = "moderation_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[Optional[int]] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    gmail_message_id: Mapped[Optional[str]] = mapped_column(String(128))
    event: Mapped[str] = mapped_column(String(30), nullable=False)
    toxicity_score: Mapped[Optional[float]] = mapped_column(Float)
    model_version: Mapped[Optional[str]] = mapped_column(String(64))
    severity: Mapped[Optional[str]] = mapped_column(String(20))
    action: Mapped[Optional[str]] = mapped_column(String(20))
    actor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    details: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    message: Mapped[Optional[Message]] = relationship(back_populates="logs")


class ReviewItem(Base):
    __tablename__ = "review_queue"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    reviewer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decision_note: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    message: Mapped[Message] = relationship(back_populates="review")
    reviewer: Mapped[Optional[User]] = relationship(foreign_keys=[reviewer_id])

    __table_args__ = (CheckConstraint("status IN ('pending','approved','rejected')", name="ck_review_status"),)
