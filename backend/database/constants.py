"""Shared status vocabulary and severity thresholds (development plan, section 7).

These values are stored in the database, so every member (backend, frontend,
tests) should import them from here instead of hard-coding strings.

Thresholds are *initial design values*, not validated probabilities. Update
them from the validation threshold sweep produced by ``ml/evaluate.py``.
Boundaries are half-open: a score belongs to the band whose lower bound it
meets, so 0.30 is LOW and 0.2999 is SAFE.
"""

import os
from enum import Enum
from typing import Optional


class Severity(str, Enum):
    SAFE = "safe"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    BYPASSED = "bypassed"  # sender exempted -> model not run, score is NULL


class Action(str, Enum):
    ALLOW = "allow"
    WARN = "warn"
    REVIEW = "review"
    RESTRICT = "restrict"


class MessageStatus(str, Enum):
    ALLOWED = "allowed"                # safe or exempted
    WARNED = "warned"                  # low: waiting for user Allow/View or Hide/Cancel
    USER_ALLOWED = "user_allowed"      # user chose Allow/View on a warning
    USER_HIDDEN = "user_hidden"        # user chose Hide/Cancel on a warning
    PENDING_REVIEW = "pending_review"  # medium: in moderator queue
    APPROVED = "approved"              # moderator approved -> visible
    REJECTED = "rejected"              # moderator rejected -> stays hidden
    RESTRICTED = "restricted"          # high: hidden automatically


class ReviewStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class UserRole(str, Enum):
    USER = "user"
    MODERATOR = "moderator"


class LogEvent(str, Enum):
    CLASSIFIED = "classified"
    BYPASSED = "bypassed"
    USER_ALLOWED = "user_allowed"
    USER_HIDDEN = "user_hidden"
    REVIEW_APPROVED = "review_approved"
    REVIEW_REJECTED = "review_rejected"
    PROCESSING_ERROR = "processing_error"


LOW_THRESHOLD = float(os.getenv("THRESHOLD_LOW", "0.30"))
MEDIUM_THRESHOLD = float(os.getenv("THRESHOLD_MEDIUM", "0.50"))
HIGH_THRESHOLD = float(os.getenv("THRESHOLD_HIGH", "0.80"))

SEVERITY_ACTION = {
    Severity.SAFE: Action.ALLOW,
    Severity.LOW: Action.WARN,
    Severity.MEDIUM: Action.REVIEW,
    Severity.HIGH: Action.RESTRICT,
    Severity.BYPASSED: Action.ALLOW,
}

ACTION_STATUS = {
    Action.ALLOW: MessageStatus.ALLOWED,
    Action.WARN: MessageStatus.WARNED,
    Action.REVIEW: MessageStatus.PENDING_REVIEW,
    Action.RESTRICT: MessageStatus.RESTRICTED,
}


def severity_for_score(score: Optional[float]) -> Severity:
    """Map a model score to a severity band. ``None`` means the sender was exempted."""
    if score is None:
        return Severity.BYPASSED
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        raise TypeError("score must be a float in [0, 1] or None")
    if not 0.0 <= score <= 1.0:
        raise ValueError(f"score must be in [0, 1], got {score}")
    if score >= HIGH_THRESHOLD:
        return Severity.HIGH
    if score >= MEDIUM_THRESHOLD:
        return Severity.MEDIUM
    if score >= LOW_THRESHOLD:
        return Severity.LOW
    return Severity.SAFE


def action_for_severity(severity: Severity) -> Action:
    return SEVERITY_ACTION[Severity(severity)]
