"""Gmail retrieval behaviour with a mocked client: duplicates, pagination and API failures."""

import pytest

from backend.database import crud
from backend.database.models import Message
from pipeline_stub import CountingClassifier, FakeGmailClient, process_message, sync_mailbox


def _m(i, sender="s@example.com", body=None):
    return {"id": f"gm-{i}", "sender": sender, "subject": f"subject {i}", "body": body or f"body {i}"}


def test_sync_processes_all_pages(db, user):
    gmail = FakeGmailClient([[_m(1), _m(2)], [_m(3)]])
    clf = CountingClassifier()
    assert sync_mailbox(db, user.id, gmail, clf) == {"processed": 3, "skipped_duplicates": 0, "errors": 0}
    assert db.query(Message).count() == 3


def test_second_sync_does_not_reprocess(db, user):
    gmail = FakeGmailClient([[_m(1), _m(2)]])
    clf = CountingClassifier()
    sync_mailbox(db, user.id, gmail, clf)
    gmail.get_calls.clear()
    summary = sync_mailbox(db, user.id, gmail, clf)
    assert summary == {"processed": 0, "skipped_duplicates": 2, "errors": 0}
    assert gmail.get_calls == [] and len(clf.calls) == 2  # no refetch, no re-inference


def test_duplicate_ids_across_pages_processed_once(db, user):
    gmail = FakeGmailClient([[_m(1), _m(2)], [_m(2), _m(3)]])
    clf = CountingClassifier()
    summary = sync_mailbox(db, user.id, gmail, clf)
    assert summary["processed"] == 3 and len(clf.calls) == 3


def test_direct_duplicate_insert_raises(db, user):
    kw = dict(gmail_message_id="dup", sender="a@example.com", exempted=False, toxicity_score=0.1, model_version="v")
    crud.record_moderation_result(db, user.id, **kw)
    with pytest.raises(crud.DuplicateMessageError):
        crud.record_moderation_result(db, user.id, **kw)
    assert process_message(db, user.id, {"id": "dup", "sender": "a@example.com"}, CountingClassifier()) is None


def test_same_gmail_id_allowed_for_different_users(db, user, other_user):
    clf = CountingClassifier()
    assert process_message(db, user.id, _m(1), clf) is not None
    assert process_message(db, other_user.id, _m(1), clf) is not None


def test_list_failure_is_logged_and_nothing_written(db, user):
    gmail = FakeGmailClient([[_m(1)], [_m(2)]], fail_on_page=1)
    summary = sync_mailbox(db, user.id, gmail, CountingClassifier())
    assert summary == {"processed": 0, "skipped_duplicates": 0, "errors": 1}
    assert db.query(Message).count() == 0
    assert crud.list_logs(db, user.id)[0].event == "processing_error"


def test_single_message_failure_does_not_stop_sync(db, user):
    gmail = FakeGmailClient([[_m(1), _m(2), _m(3)]], fail_on_get="gm-2")
    summary = sync_mailbox(db, user.id, gmail, CountingClassifier())
    assert summary == {"processed": 2, "skipped_duplicates": 0, "errors": 1}
    err = crud.list_logs(db, user.id, event="processing_error")[0]
    assert err.gmail_message_id == "gm-2"
    # failed message is retried on the next sync once the API recovers
    gmail.fail_on_get = None
    assert sync_mailbox(db, user.id, gmail, CountingClassifier())["processed"] == 1


def test_gmail_connection_state(db, user):
    crud.set_gmail_connected(db, user.id, True, history_id="12345")
    u = crud.get_user(db, user.id)
    assert u.gmail_connected and u.last_history_id == "12345"
