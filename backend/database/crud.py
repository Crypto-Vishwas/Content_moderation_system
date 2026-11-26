"""CRUD and workflow-level persistence helpers.

Every write function commits its own transaction so route handlers stay thin.
Functions raise the domain errors below; routes should map them to HTTP codes:

==========================  =====
NotFoundError               404
DuplicateMessageError       409 (or treat as "already processed" and skip)
InvalidStateError           409
PermissionDeniedError       403
ValueError                  422
==========================  =====
"""

import os
import re
from datetime import datetime, timezone
from email.utils import parseaddr
from typing import Dict, Iterable, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from backend.database.constants import (
    ACTION_STATUS,
    Action,
    LogEvent,
    MessageStatus,
    ReviewStatus,
    Severity,
    UserRole,
    action_for_severity,
    severity_for_score,
)
from backend.database.models import ContactPreference, Message, ModerationLog, OAuthToken, ReviewItem, User

SNIPPET_MAX_CHARS = int(os.getenv("SNIPPET_MAX_CHARS", "200"))
STORE_SNIPPETS = os.getenv("STORE_SNIPPETS", "true").lower() == "true"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class NotFoundError(LookupError):
    pass


class DuplicateMessageError(Exception):
    pass


class InvalidStateError(Exception):
    pass


class PermissionDeniedError(Exception):
    pass


# ---- helpers -----------------------------------------------------------------
def _now() -> datetime:
    return datetime.now(timezone.utc)


def parse_sender(raw: str) -> Tuple[Optional[str], str]:
    """'Alice <Alice@Example.com>' -> ('Alice', 'alice@example.com')."""
    name, addr = parseaddr(raw or "")
    return (name or None), normalize_email(addr or raw)


def normalize_email(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("email must be a string")
    _, addr = parseaddr(value.strip())
    addr = (addr or value).strip().lower()
    if not _EMAIL_RE.match(addr):
        raise ValueError(f"invalid e-mail address: {value!r}")
    return addr


def make_snippet(body: Optional[str]) -> Optional[str]:
    if not STORE_SNIPPETS or not body:
        return None
    text = " ".join(body.split())
    return text[:SNIPPET_MAX_CHARS] or None


def _log(db: Session, *, user_id: int, event: LogEvent, message: Optional[Message] = None,
         actor_id: Optional[int] = None, details: Optional[str] = None,
         gmail_message_id: Optional[str] = None) -> ModerationLog:
    entry = ModerationLog(
        user_id=user_id,
        event=LogEvent(event).value,
        message=message,
        gmail_message_id=message.gmail_message_id if message is not None else gmail_message_id,
        toxicity_score=message.toxicity_score if message is not None else None,
        model_version=message.model_version if message is not None else None,
        severity=message.severity if message is not None else None,
        action=message.action if message is not None else None,
        actor_id=actor_id,
        details=details,
    )
    db.add(entry)
    return entry


# ---- users -------------------------------------------------------------------
def get_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError(f"user {user_id} not found")
    return user


def get_user_by_email(db: Session, email: str) -> Optional[User]:
    return db.scalar(select(User).where(User.email == normalize_email(email)))


def get_or_create_user(db: Session, email: str, display_name: Optional[str] = None,
                       role: UserRole = UserRole.USER) -> User:
    user = get_user_by_email(db, email)
    if user is None:
        user = User(email=normalize_email(email), display_name=display_name, role=UserRole(role).value)
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


def set_gmail_connected(db: Session, user_id: int, connected: bool,
                        history_id: Optional[str] = None) -> User:
    user = get_user(db, user_id)
    user.gmail_connected = connected
    if history_id is not None:
        user.last_history_id = history_id
    db.commit()
    return user


def set_user_role(db: Session, user_id: int, role: UserRole) -> User:
    user = get_user(db, user_id)
    user.role = UserRole(role).value
    db.commit()
    return user


# ---- OAuth tokens ------------------------------------------------------------
def save_oauth_token(db: Session, user_id: int, token_json: str) -> None:
    row = db.scalar(select(OAuthToken).where(OAuthToken.user_id == user_id))
    if row is None:
        db.add(OAuthToken(user_id=user_id, token_json=token_json))
    else:
        row.token_json = token_json
    db.commit()


def get_oauth_token(db: Session, user_id: int) -> Optional[str]:
    return db.scalar(select(OAuthToken.token_json).where(OAuthToken.user_id == user_id))


def delete_oauth_token(db: Session, user_id: int) -> None:
    row = db.scalar(select(OAuthToken).where(OAuthToken.user_id == user_id))
    if row is not None:
        db.delete(row)
        db.commit()


# ---- contact preferences -----------------------------------------------------
def list_preferences(db: Session, user_id: int) -> List[ContactPreference]:
    return list(db.scalars(
        select(ContactPreference).where(ContactPreference.user_id == user_id).order_by(ContactPreference.sender_email)
    ))


def get_preference(db: Session, user_id: int, sender_email: str) -> Optional[ContactPreference]:
    return db.scalar(select(ContactPreference).where(
        ContactPreference.user_id == user_id,
        ContactPreference.sender_email == normalize_email(sender_email),
    ))


def upsert_preference(db: Session, user_id: int, sender_email: str, detection_enabled: bool = True,
                      display_name: Optional[str] = None) -> ContactPreference:
    """Create or update the (user, sender) preference; never creates duplicates."""
    get_user(db, user_id)
    pref = get_preference(db, user_id, sender_email)
    if pref is None:
        pref = ContactPreference(user_id=user_id, sender_email=normalize_email(sender_email),
                                 detection_enabled=detection_enabled, display_name=display_name)
        db.add(pref)
    else:
        pref.detection_enabled = detection_enabled
        if display_name is not None:
            pref.display_name = display_name
    db.commit()
    db.refresh(pref)
    return pref


def replace_preferences(db: Session, user_id: int, items: Iterable[Dict]) -> List[ContactPreference]:
    """``PUT /preferences`` semantics: the list given becomes the user's full list."""
    get_user(db, user_id)
    wanted: Dict[str, Dict] = {}
    for item in items:
        wanted[normalize_email(item["sender_email"])] = item  # last one wins on duplicates
    existing = {p.sender_email: p for p in list_preferences(db, user_id)}
    for email, pref in existing.items():
        if email not in wanted:
            db.delete(pref)
    for email, item in wanted.items():
        pref = existing.get(email)
        if pref is None:
            pref = ContactPreference(user_id=user_id, sender_email=email)
            db.add(pref)
        pref.detection_enabled = bool(item.get("detection_enabled", True))
        pref.display_name = item.get("display_name")
    db.commit()
    return list_preferences(db, user_id)


def set_detection_enabled(db: Session, user_id: int, sender_email: str, enabled: bool) -> ContactPreference:
    pref = get_preference(db, user_id, sender_email)
    if pref is None:
        raise NotFoundError(f"no preference for {sender_email}")
    pref.detection_enabled = enabled
    db.commit()
    return pref


def delete_preference(db: Session, user_id: int, sender_email: str) -> None:
    pref = get_preference(db, user_id, sender_email)
    if pref is None:
        raise NotFoundError(f"no preference for {sender_email}")
    db.delete(pref)
    db.commit()


def is_sender_exempt(db: Session, user_id: int, sender: str) -> bool:
    """True when this user disabled toxicity detection for the sender.

    Unknown senders (no preference row) are NOT exempt. ``sender`` may be a raw
    From header such as ``'Bob <bob@x.com>'``.
    """
    try:
        _, email = parse_sender(sender)
    except ValueError:
        return False
    pref = get_preference(db, user_id, email)
    return pref is not None and not pref.detection_enabled


# ---- messages ----------------------------------------------------------------
def message_exists(db: Session, user_id: int, gmail_message_id: str) -> bool:
    return db.scalar(select(Message.id).where(
        Message.user_id == user_id, Message.gmail_message_id == gmail_message_id
    )) is not None


def get_message(db: Session, message_id: int, user_id: Optional[int] = None) -> Message:
    msg = db.get(Message, message_id)
    if msg is None or (user_id is not None and msg.user_id != user_id):
        raise NotFoundError(f"message {message_id} not found")
    return msg


def record_moderation_result(
    db: Session,
    user_id: int,
    *,
    gmail_message_id: str,
    sender: str,
    subject: Optional[str] = None,
    body: Optional[str] = None,
    thread_id: Optional[str] = None,
    received_at: Optional[datetime] = None,
    exempted: bool,
    toxicity_score: Optional[float] = None,
    model_version: Optional[str] = None,
) -> Message:
    """Persist one moderation decision atomically: message + log (+ review item if medium).

    * Exempted -> score/model_version must be None; severity 'bypassed', action 'allow'.
    * Otherwise severity/action/status follow the thresholds in ``constants``.
    * Raises ``DuplicateMessageError`` if this Gmail ID was already stored for the user.
    """
    if exempted:
        if toxicity_score is not None:
            raise ValueError("exempted messages must not carry a toxicity score")
        model_version = None
    elif toxicity_score is None:
        raise ValueError("non-exempted messages require a toxicity score")

    severity = severity_for_score(None if exempted else toxicity_score)
    action = action_for_severity(severity)
    status = ACTION_STATUS[action]
    sender_name, sender_email = parse_sender(sender)

    if message_exists(db, user_id, gmail_message_id):
        raise DuplicateMessageError(gmail_message_id)

    msg = Message(
        user_id=user_id,
        gmail_message_id=gmail_message_id,
        thread_id=thread_id,
        sender_email=sender_email,
        sender_name=sender_name,
        subject=(subject or None) and subject[:500],
        snippet=make_snippet(body),
        received_at=received_at,
        exempted=exempted,
        toxicity_score=None if exempted else float(toxicity_score),
        model_version=model_version,
        severity=severity.value,
        action=action.value,
        status=status.value,
    )
    db.add(msg)
    if action == Action.REVIEW:
        db.add(ReviewItem(message=msg, status=ReviewStatus.PENDING.value))
    _log(db, user_id=user_id, message=msg, event=LogEvent.BYPASSED if exempted else LogEvent.CLASSIFIED)
    try:
        db.commit()
    except IntegrityError as exc:  # race: another worker inserted the same ID
        db.rollback()
        if message_exists(db, user_id, gmail_message_id):
            raise DuplicateMessageError(gmail_message_id) from exc
        raise
    db.refresh(msg)
    return msg


def log_processing_error(db: Session, user_id: int, details: str,
                         gmail_message_id: Optional[str] = None) -> ModerationLog:
    entry = _log(db, user_id=user_id, event=LogEvent.PROCESSING_ERROR, details=details[:2000],
                 gmail_message_id=gmail_message_id)
    db.commit()
    return entry


def list_messages(db: Session, user_id: int, *, status: Optional[str] = None,
                  severity: Optional[str] = None, limit: int = 50, offset: int = 0) -> List[Message]:
    q = select(Message).where(Message.user_id == user_id)
    if status:
        q = q.where(Message.status == MessageStatus(status).value)
    if severity:
        q = q.where(Message.severity == Severity(severity).value)
    q = q.order_by(Message.processed_at.desc(), Message.id.desc()).limit(min(limit, 500)).offset(offset)
    return list(db.scalars(q))


def dashboard_counts(db: Session, user_id: int) -> Dict[str, int]:
    rows = db.execute(
        select(Message.severity, func.count()).where(Message.user_id == user_id).group_by(Message.severity)
    ).all()
    by_sev = {sev: n for sev, n in rows}
    return {
        "processed": sum(by_sev.values()),
        "safe": by_sev.get(Severity.SAFE.value, 0),
        "warned": by_sev.get(Severity.LOW.value, 0),
        "flagged": by_sev.get(Severity.MEDIUM.value, 0),
        "restricted": by_sev.get(Severity.HIGH.value, 0),
        "exempted": by_sev.get(Severity.BYPASSED.value, 0),
    }


def apply_warning_decision(db: Session, user_id: int, message_id: int, allow: bool) -> Message:
    """User response to the warning modal (Allow/View vs Hide/Cancel). Only for 'warned' messages."""
    msg = get_message(db, message_id, user_id=user_id)
    if msg.status not in (MessageStatus.WARNED.value, MessageStatus.USER_ALLOWED.value,
                          MessageStatus.USER_HIDDEN.value):
        raise InvalidStateError(f"message {message_id} is '{msg.status}', not a warning")
    msg.status = (MessageStatus.USER_ALLOWED if allow else MessageStatus.USER_HIDDEN).value
    _log(db, user_id=user_id, message=msg, actor_id=user_id,
         event=LogEvent.USER_ALLOWED if allow else LogEvent.USER_HIDDEN)
    db.commit()
    return msg


# ---- review queue ------------------------------------------------------------
def list_review_queue(db: Session, status: ReviewStatus = ReviewStatus.PENDING,
                      limit: int = 50, offset: int = 0) -> List[ReviewItem]:
    q = (select(ReviewItem).options(selectinload(ReviewItem.message))
         .where(ReviewItem.status == ReviewStatus(status).value)
         .order_by(ReviewItem.created_at.asc(), ReviewItem.id.asc()).limit(min(limit, 500)).offset(offset))
    return list(db.scalars(q))


def list_review_history(db: Session, limit: int = 50) -> List[ReviewItem]:
    q = (select(ReviewItem).options(selectinload(ReviewItem.message))
         .where(ReviewItem.status != ReviewStatus.PENDING.value)
         .order_by(ReviewItem.decided_at.desc()).limit(min(limit, 500)))
    return list(db.scalars(q))


def decide_review(db: Session, review_id: int, reviewer_id: int, decision: ReviewStatus,
                  note: Optional[str] = None) -> ReviewItem:
    """Moderator approves (message becomes visible) or rejects (stays hidden). One decision only."""
    decision = ReviewStatus(decision)
    if decision == ReviewStatus.PENDING:
        raise ValueError("decision must be approved or rejected")
    reviewer = get_user(db, reviewer_id)
    if reviewer.role != UserRole.MODERATOR.value:
        raise PermissionDeniedError("only moderators can decide reviews")
    item = db.get(ReviewItem, review_id)
    if item is None:
        raise NotFoundError(f"review {review_id} not found")
    if item.status != ReviewStatus.PENDING.value:
        raise InvalidStateError(f"review {review_id} already {item.status}")

    item.status = decision.value
    item.reviewer_id = reviewer_id
    item.decision_note = note
    item.decided_at = _now()
    msg = item.message
    approved = decision == ReviewStatus.APPROVED
    msg.status = (MessageStatus.APPROVED if approved else MessageStatus.REJECTED).value
    _log(db, user_id=msg.user_id, message=msg, actor_id=reviewer_id, details=note,
         event=LogEvent.REVIEW_APPROVED if approved else LogEvent.REVIEW_REJECTED)
    db.commit()
    return item


# ---- logs --------------------------------------------------------------------
def list_logs(db: Session, user_id: Optional[int] = None, *, event: Optional[str] = None,
              message_id: Optional[int] = None, limit: int = 100, offset: int = 0) -> List[ModerationLog]:
    q = select(ModerationLog)
    if user_id is not None:
        q = q.where(ModerationLog.user_id == user_id)
    if event:
        q = q.where(ModerationLog.event == LogEvent(event).value)
    if message_id is not None:
        q = q.where(ModerationLog.message_id == message_id)
    q = q.order_by(ModerationLog.created_at.desc(), ModerationLog.id.desc()).limit(min(limit, 1000)).offset(offset)
    return list(db.scalars(q))
