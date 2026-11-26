"""Test doubles for the moderation pipeline: a fake Gmail client and a counting classifier.

``process_message`` / ``sync_mailbox`` are re-exported from the real
``backend/services/moderation_service.py``.
"""

from typing import Dict, List, Optional

from backend.services.gmail_service import GmailAPIError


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


# The real pipeline: tests now exercise backend/services/moderation_service.py.
from backend.services.moderation_service import process_message, sync_mailbox  # noqa: E402,F401


class CountingClassifier:
    """Deterministic fake model; counts calls.

    The pipeline scores "subject\nbody", so a table key matches when it is
    contained in the scored text.
    """

    def __init__(self, scores: Optional[Dict[str, float]] = None, default: float = 0.05,
                 version: str = "distilbert-test"):
        self.scores = scores or {}
        self.default = default
        self.version = version
        self.calls: List[str] = []

    def __call__(self, text: str) -> Dict:
        self.calls.append(text)
        score = next((v for k, v in self.scores.items() if k and k in text), self.default)
        return {"toxicity_score": score, "model_version": self.version}
