"""Moderation pipeline (development plan, sections 4 and 13):

retrieve -> extract -> check sender exemption -> (if not exempt) classify ->
severity -> record + action

The classifier is any callable ``text -> {"toxicity_score", "model_version"}``
(``ml.inference`` contract). The Gmail client is anything with
``list_message_ids()`` and ``get_message(id)`` (see ``gmail_service``).
"""

import logging
import re
from typing import Callable, Dict, Optional, Protocol

from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import crud
from backend.database.constants import action_for_severity, severity_for_score
from backend.database.models import Message
from backend.services.gmail_service import GmailAPIError

log = logging.getLogger(__name__)

Classifier = Callable[[str], Dict]


class ModelUnavailableError(RuntimeError):
    pass


class GmailClient(Protocol):
    def list_message_ids(self): ...

    def get_message(self, msg_id: str) -> Dict: ...


# ---- classifiers ---------------------------------------------------------------
_MOCK_WORDS = re.compile(r"\b(idiot|stupid|dumb|garbage|shut up|hate|kill|loser|moron|abusive)\b", re.I)


def mock_classifier(text: str) -> Dict:
    """Deterministic keyword scorer for demos/tests (MODEL_MODE=mock). Not a real model."""
    hits = len(_MOCK_WORDS.findall(text or ""))
    return {"toxicity_score": round(min(0.97, 0.04 + 0.32 * hits), 4), "model_version": "mock-keywords"}


def real_classifier(text: str) -> Dict:
    try:
        from ml.inference import ModelNotAvailableError, predict_toxicity_long
    except ImportError as exc:  # torch / transformers not installed
        raise ModelUnavailableError(f"ML dependencies missing: {exc}") from exc
    try:
        return predict_toxicity_long(text)  # max over windows: long e-mails are fully covered
    except ModelNotAvailableError as exc:
        raise ModelUnavailableError(str(exc)) from exc


def get_classifier() -> Classifier:
    return mock_classifier if settings.model_mode == "mock" else real_classifier


def model_status() -> Dict:
    if settings.model_mode == "mock":
        return {"mode": "mock", "loaded": True, "model_version": "mock-keywords"}
    try:
        from ml.inference import get_classifier as load

        clf = load()
        return {"mode": "real", "loaded": True, "model_version": clf.model_version}
    except Exception as exc:  # noqa: BLE001 — report any load problem as degraded
        return {"mode": "real", "loaded": False, "error": str(exc)}


# ---- pipeline ------------------------------------------------------------------
def text_for_model(msg: Dict) -> str:
    subject = (msg.get("subject") or "").strip()
    body = (msg.get("body") or "").strip()
    return f"{subject}\n{body}".strip()


def analyze_text(db: Session, user_id: int, text: str, sender: Optional[str], classify: Classifier) -> Dict:
    """POST /moderate: score supplied text without storing it."""
    if sender and crud.is_sender_exempt(db, user_id, sender):
        return {"toxicity_score": None, "severity": "bypassed", "action": "allow",
                "model_version": None, "exempted": True}
    result = classify(text)
    severity = severity_for_score(result["toxicity_score"])
    return {"toxicity_score": result["toxicity_score"], "severity": severity.value,
            "action": action_for_severity(severity).value, "model_version": result["model_version"],
            "exempted": False}


def process_message(db: Session, user_id: int, msg: Dict, classify: Classifier) -> Optional[Message]:
    """Moderate one extracted message. Returns None if it was already processed."""
    if crud.message_exists(db, user_id, msg["id"]):
        return None
    exempt = crud.is_sender_exempt(db, user_id, msg["sender"])
    result = None if exempt else classify(text_for_model(msg))  # model only when required
    try:
        return crud.record_moderation_result(
            db, user_id,
            gmail_message_id=msg["id"], sender=msg["sender"], subject=msg.get("subject"),
            body=msg.get("body"), thread_id=msg.get("thread_id"), received_at=msg.get("received_at"),
            exempted=exempt,
            toxicity_score=None if exempt else result["toxicity_score"],
            model_version=None if exempt else result["model_version"],
        )
    except crud.DuplicateMessageError:
        return None


def sync_mailbox(db: Session, user_id: int, gmail: GmailClient, classify: Classifier) -> Dict:
    """Fetch and moderate new messages. One bad message never stops the whole sync."""
    summary = {"processed": 0, "skipped_duplicates": 0, "errors": 0}
    try:
        ids = gmail.list_message_ids()
    except GmailAPIError as exc:
        crud.log_processing_error(db, user_id, f"list failed: {exc}")
        raise
    for msg_id in dict.fromkeys(ids):  # de-dup IDs repeated across pages, keep order
        if crud.message_exists(db, user_id, msg_id):
            summary["skipped_duplicates"] += 1
            continue
        try:
            msg = gmail.get_message(msg_id)
            stored = process_message(db, user_id, msg, classify)
        except GmailAPIError as exc:
            crud.log_processing_error(db, user_id, str(exc), gmail_message_id=msg_id)
            summary["errors"] += 1
            if exc.reauth_required:
                raise
            continue
        except ModelUnavailableError:
            raise
        except Exception as exc:  # noqa: BLE001 — malformed message etc.; keep going
            log.exception("failed to process %s", msg_id)
            db.rollback()
            crud.log_processing_error(db, user_id, f"{type(exc).__name__}: {exc}", gmail_message_id=msg_id)
            summary["errors"] += 1
            continue
        if stored is None:
            summary["skipped_duplicates"] += 1
        else:
            summary["processed"] += 1
    return summary
