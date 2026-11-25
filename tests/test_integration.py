"""End-to-end workflow (plan section 13) without Gmail:
sample message + sender -> exemption lookup -> classifier (only if enabled) -> severity action -> dashboard -> log.

The classifier is the ML contract ``predict_toxicity(text) -> {toxicity_score, model_version}``.
If ``ml/saved_model`` exists and torch is installed, one extra test runs the real model.
"""

import json
from pathlib import Path

import pytest

from backend.database import crud
from backend.database.constants import ReviewStatus
from backend.database.init_db import FIXTURE, seed
from pipeline_stub import CountingClassifier, FakeGmailClient, sync_mailbox

ROOT = Path(__file__).resolve().parents[1]


def test_full_workflow_with_fixture_data(db, user, moderator):
    data = json.loads(FIXTURE.read_text())
    for p in data["preferences"]:
        crud.upsert_preference(db, user.id, p["sender_email"], p["detection_enabled"])
    clf = CountingClassifier({m["body"]: m["demo_score"] for m in data["messages"]})
    gmail = FakeGmailClient([[{"id": m["gmail_message_id"], **m} for m in data["messages"]]])

    summary = sync_mailbox(db, user.id, gmail, clf)
    assert summary["processed"] == 6 and summary["errors"] == 0
    assert len(clf.calls) == 5  # best.friend@ is exempt -> 1 message skipped inference

    assert crud.dashboard_counts(db, user.id) == {
        "processed": 6, "safe": 2, "warned": 1, "flagged": 1, "restricted": 1, "exempted": 1}

    item = crud.list_review_queue(db)[0]
    crud.decide_review(db, item.id, moderator.id, ReviewStatus.REJECTED, note="abusive")
    warned = crud.list_messages(db, user.id, status="warned")[0]
    crud.apply_warning_decision(db, user.id, warned.id, allow=False)

    statuses = {m.gmail_message_id: m.status for m in crud.list_messages(db, user.id)}
    assert statuses == {
        "demo-001": "allowed", "demo-002": "user_hidden", "demo-003": "rejected",
        "demo-004": "restricted", "demo-005": "allowed", "demo-006": "allowed"}
    events = [log.event for log in crud.list_logs(db, user.id)]
    assert events.count("classified") == 5 and events.count("bypassed") == 1
    assert "review_rejected" in events and "user_hidden" in events


def test_seed_script_is_idempotent(db):
    first = seed(db)
    second = seed(db)
    assert first["messages_created"] == 6 and second["messages_created"] == 0


def test_toggling_exemption_affects_only_future_messages(db, user):
    clf = CountingClassifier(default=0.9)
    gmail = FakeGmailClient([[{"id": "1", "sender": "pal@example.com", "body": "a"}]])
    sync_mailbox(db, user.id, gmail, clf)
    crud.upsert_preference(db, user.id, "pal@example.com", detection_enabled=False)
    gmail.pages.append([{"id": "2", "sender": "pal@example.com", "body": "b"}])
    sync_mailbox(db, user.id, gmail, clf)
    msgs = {m.gmail_message_id: m for m in crud.list_messages(db, user.id)}
    assert msgs["1"].status == "restricted" and msgs["1"].toxicity_score == 0.9
    assert msgs["2"].exempted and msgs["2"].toxicity_score is None
    assert clf.calls == ["a"]


def _real_model_available():
    if not (ROOT / "ml" / "saved_model" / "config.json").exists():
        return False
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except ImportError:
        return False
    return True


@pytest.mark.skipif(not _real_model_available(), reason="trained model / torch not available")
def test_real_model_end_to_end(db, user):
    from ml.inference import predict_toxicity

    gmail = FakeGmailClient([[{"id": "real-1", "sender": "a@example.com", "body": "Thanks, see you at lunch!"}]])
    sync_mailbox(db, user.id, gmail, predict_toxicity)
    msg = crud.list_messages(db, user.id)[0]
    assert 0.0 <= msg.toxicity_score <= 1.0 and msg.model_version
