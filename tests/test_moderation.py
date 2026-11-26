import pytest

from backend.database import crud
from backend.database.constants import (
    Action,
    MessageStatus,
    Severity,
    action_for_severity,
    severity_for_score,
)
from backend.database.models import ModerationLog, ReviewItem
from backend.database.schemas import MessageOut
from pipeline_stub import CountingClassifier, process_message


@pytest.mark.parametrize("score,expected", [
    (0.0, Severity.SAFE),
    (0.29, Severity.SAFE),
    (0.2999, Severity.SAFE),
    (0.30, Severity.LOW),
    (0.49, Severity.LOW),
    (0.4999, Severity.LOW),
    (0.50, Severity.MEDIUM),
    (0.79, Severity.MEDIUM),
    (0.7999, Severity.MEDIUM),
    (0.80, Severity.HIGH),
    (1.0, Severity.HIGH),
    (None, Severity.BYPASSED),
])
def test_threshold_boundaries(score, expected):
    assert severity_for_score(score) == expected


@pytest.mark.parametrize("bad", [-0.01, 1.01, float("nan")])
def test_out_of_range_scores_rejected(bad):
    with pytest.raises(ValueError):
        severity_for_score(bad)


@pytest.mark.parametrize("bad", ["0.5", True])
def test_non_numeric_scores_rejected(bad):
    with pytest.raises(TypeError):
        severity_for_score(bad)


def test_severity_to_action_mapping():
    assert action_for_severity(Severity.SAFE) == Action.ALLOW
    assert action_for_severity(Severity.LOW) == Action.WARN
    assert action_for_severity(Severity.MEDIUM) == Action.REVIEW
    assert action_for_severity(Severity.HIGH) == Action.RESTRICT
    assert action_for_severity(Severity.BYPASSED) == Action.ALLOW


@pytest.mark.parametrize("score,status,queued", [
    (0.10, MessageStatus.ALLOWED, False),
    (0.35, MessageStatus.WARNED, False),
    (0.60, MessageStatus.PENDING_REVIEW, True),
    (0.95, MessageStatus.RESTRICTED, False),
])
def test_non_exempt_message_is_classified_and_routed(db, user, score, status, queued):
    clf = CountingClassifier(default=score)
    msg = process_message(db, user.id, {"id": "m1", "sender": "x@example.com", "subject": "s", "body": "text"}, clf)
    assert clf.calls == ["s\ntext"]  # subject + body
    assert msg.toxicity_score == score and msg.model_version == "distilbert-test"
    assert msg.status == status.value and not msg.exempted
    assert (db.query(ReviewItem).count() == 1) is queued
    log = db.query(ModerationLog).one()
    assert (log.event, log.toxicity_score, log.model_version) == ("classified", score, "distilbert-test")


def test_exempt_sender_bypasses_model_and_stores_null_score(db, user):
    crud.upsert_preference(db, user.id, "friend@example.com", detection_enabled=False)
    clf = CountingClassifier(default=0.99)
    msg = process_message(db, user.id, {"id": "m2", "sender": "Friend <friend@example.com>", "body": "you idiot"}, clf)
    assert clf.calls == []  # model never invoked
    assert msg.exempted and msg.toxicity_score is None and msg.model_version is None
    assert (msg.severity, msg.action, msg.status) == ("bypassed", "allow", "allowed")
    assert db.query(ModerationLog).one().event == "bypassed"


def test_enabled_preference_still_runs_model(db, user):
    crud.upsert_preference(db, user.id, "news@example.org", detection_enabled=True)
    clf = CountingClassifier(default=0.02)
    msg = process_message(db, user.id, {"id": "m3", "sender": "news@example.org", "body": "digest"}, clf)
    assert clf.calls == ["digest"] and msg.toxicity_score == 0.02


def test_record_result_validates_exempt_score_combination(db, user):
    with pytest.raises(ValueError):
        crud.record_moderation_result(db, user.id, gmail_message_id="a", sender="a@example.com",
                                      exempted=True, toxicity_score=0.5)
    with pytest.raises(ValueError):
        crud.record_moderation_result(db, user.id, gmail_message_id="b", sender="a@example.com",
                                      exempted=False, toxicity_score=None)


def test_email_content_is_minimised(db, user):
    long_body = "word " * 1000
    msg = crud.record_moderation_result(db, user.id, gmail_message_id="c", sender="a@example.com",
                                        body=long_body, exempted=False, toxicity_score=0.1, model_version="v")
    assert msg.snippet is not None and len(msg.snippet) <= crud.SNIPPET_MAX_CHARS
    assert not hasattr(msg, "body")


def test_message_schema_serialises(db, user):
    msg = crud.record_moderation_result(db, user.id, gmail_message_id="d", sender="Bob <bob@example.com>",
                                        subject="hi", exempted=False, toxicity_score=0.4, model_version="v")
    out = MessageOut.model_validate(msg).model_dump(mode="json")
    assert out["sender_email"] == "bob@example.com" and out["sender_name"] == "Bob"
    assert out["severity"] == "low" and out["status"] == "warned" and out["toxicity_score"] == 0.4


def test_dashboard_counts(db, user, other_user):
    for i, s in enumerate([0.1, 0.2, 0.35, 0.6, 0.9]):
        crud.record_moderation_result(db, user.id, gmail_message_id=f"g{i}", sender="a@example.com",
                                      exempted=False, toxicity_score=s, model_version="v")
    crud.record_moderation_result(db, user.id, gmail_message_id="ex", sender="a@example.com", exempted=True)
    crud.record_moderation_result(db, other_user.id, gmail_message_id="g0", sender="a@example.com",
                                  exempted=False, toxicity_score=0.9, model_version="v")
    assert crud.dashboard_counts(db, user.id) == {
        "processed": 6, "safe": 2, "warned": 1, "flagged": 1, "restricted": 1, "exempted": 1}


def test_list_messages_filters(db, user):
    for i, s in enumerate([0.1, 0.95, 0.96]):
        crud.record_moderation_result(db, user.id, gmail_message_id=f"l{i}", sender="a@example.com",
                                      exempted=False, toxicity_score=s, model_version="v")
    assert len(crud.list_messages(db, user.id)) == 3
    assert len(crud.list_messages(db, user.id, status="restricted")) == 2
    assert len(crud.list_messages(db, user.id, severity="safe")) == 1
