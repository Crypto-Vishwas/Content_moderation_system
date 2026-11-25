"""Reference implementation of the moderation pipeline contract, used by tests.

retrieve -> extract -> check sender exemption -> (if not exempt) classify ->
severity -> record + action   (development plan, sections 4 and 13)

The real orchestration lives in ``backend/services/moderation_service.py``
(Member 2). These tests pin down the behaviour that service must keep; once it
lands, point ``process_message`` / ``sync_mailbox`` below at it and the tests
become integration tests of the real code.
"""

from typing import Callable, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.database import crud
from backend.database.models import Message


class GmailAPIError(Exception):
    pass


class FakeGmailClient:
    """Mimics the parts of the Gmail service the pipeline uses, including pagination."""

    def __init__(self, pages: List[List[Dict]], fail_on_page: Optional[int] = None,
                 fail_on_get: Optional[str] = None):
        self.pages = pages
        self.fail_on_page = fail_on_page
        self.fail_on_get = fail_on_get
        self.get_calls: List[str] = []

    def list_message_ids(self) -> List[str]:
        ids: List[str] = []
        for i, page in enumerate(self.pages):
            if self.fail_on_page == i:
                raise GmailAPIError(f"HTTP 500 on page {i}")
            ids.extend(m["id"] for m in page)
        return ids

    def get_message(self, msg_id: str) -> Dict:
        self.get_calls.append(msg_id)
        if msg_id == self.fail_on_get:
            raise GmailAPIError(f"HTTP 404 for {msg_id}")
        for page in self.pages:
            for m in page:
                if m["id"] == msg_id:
                    return m
        raise GmailAPIError(f"unknown id {msg_id}")


def process_message(db: Session, user_id: int, msg: Dict,
                    classify: Callable[[str], Dict]) -> Optional[Message]:
    """Returns the stored Message, or None if it was already processed."""
    if crud.message_exists(db, user_id, msg["id"]):
        return None
    exempt = crud.is_sender_exempt(db, user_id, msg["sender"])
    result = None if exempt else classify(msg.get("body", ""))
    try:
        return crud.record_moderation_result(
            db, user_id,
            gmail_message_id=msg["id"], sender=msg["sender"], subject=msg.get("subject"),
            body=msg.get("body"), exempted=exempt,
            toxicity_score=None if exempt else result["toxicity_score"],
            model_version=None if exempt else result["model_version"],
        )
    except crud.DuplicateMessageError:
        return None


def sync_mailbox(db: Session, user_id: int, gmail: FakeGmailClient,
                 classify: Callable[[str], Dict]) -> Dict:
    summary = {"processed": 0, "skipped_duplicates": 0, "errors": 0}
    try:
        ids = gmail.list_message_ids()
    except GmailAPIError as exc:
        crud.log_processing_error(db, user_id, f"list failed: {exc}")
        summary["errors"] += 1
        return summary
    for msg_id in dict.fromkeys(ids):  # de-dup IDs repeated across pages, keep order
        if crud.message_exists(db, user_id, msg_id):
            summary["skipped_duplicates"] += 1
            continue
        try:
            msg = gmail.get_message(msg_id)
        except GmailAPIError as exc:
            crud.log_processing_error(db, user_id, str(exc), gmail_message_id=msg_id)
            summary["errors"] += 1
            continue
        if process_message(db, user_id, msg, classify) is None:
            summary["skipped_duplicates"] += 1
        else:
            summary["processed"] += 1
    return summary


class CountingClassifier:
    """Deterministic fake model: score from a lookup table; counts calls."""

    def __init__(self, scores: Optional[Dict[str, float]] = None, default: float = 0.05,
                 version: str = "distilbert-test"):
        self.scores = scores or {}
        self.default = default
        self.version = version
        self.calls: List[str] = []

    def __call__(self, text: str) -> Dict:
        self.calls.append(text)
        return {"toxicity_score": self.scores.get(text, self.default), "model_version": self.version}
