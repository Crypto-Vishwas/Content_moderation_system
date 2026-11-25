import pytest

from backend.database import crud
from backend.database.constants import ReviewStatus
from backend.database.schemas import ReviewDecisionIn, ReviewItemOut


def _medium(db, user, gid="r1", score=0.6):
    return crud.record_moderation_result(db, user.id, gmail_message_id=gid, sender="t@example.com",
                                         exempted=False, toxicity_score=score, model_version="v")


def test_medium_message_enters_queue(db, user):
    msg = _medium(db, user)
    queue = crud.list_review_queue(db)
    assert len(queue) == 1 and queue[0].message.id == msg.id
    assert ReviewItemOut.model_validate(queue[0]).message.status == "pending_review"


@pytest.mark.parametrize("decision,status,event", [
    (ReviewStatus.APPROVED, "approved", "review_approved"),
    (ReviewStatus.REJECTED, "rejected", "review_rejected"),
])
def test_moderator_decision_persists(db, user, moderator, decision, status, event):
    msg = _medium(db, user)
    item = crud.list_review_queue(db)[0]
    crud.decide_review(db, item.id, moderator.id, decision, note="checked")
    db.expire_all()
    assert crud.get_message(db, msg.id).status == status
    assert crud.list_review_queue(db) == []
    history = crud.list_review_history(db)
    assert history[0].reviewer_id == moderator.id and history[0].decision_note == "checked"
    assert history[0].decided_at is not None
    log = crud.list_logs(db, user.id, message_id=msg.id)[0]
    assert (log.event, log.actor_id) == (event, moderator.id)


def test_decision_only_once(db, user, moderator):
    _medium(db, user)
    item = crud.list_review_queue(db)[0]
    crud.decide_review(db, item.id, moderator.id, ReviewStatus.APPROVED)
    with pytest.raises(crud.InvalidStateError):
        crud.decide_review(db, item.id, moderator.id, ReviewStatus.REJECTED)


def test_only_moderators_can_decide(db, user):
    _medium(db, user)
    item = crud.list_review_queue(db)[0]
    with pytest.raises(crud.PermissionDeniedError):
        crud.decide_review(db, item.id, user.id, ReviewStatus.APPROVED)


def test_unknown_review_and_pending_decision(db, user, moderator):
    with pytest.raises(crud.NotFoundError):
        crud.decide_review(db, 12345, moderator.id, ReviewStatus.APPROVED)
    with pytest.raises(ValueError):
        ReviewDecisionIn(decision="pending")


def test_queue_is_fifo(db, user):
    _medium(db, user, "a")
    _medium(db, user, "b")
    assert [i.message.gmail_message_id for i in crud.list_review_queue(db)] == ["a", "b"]


@pytest.mark.parametrize("allow,status,event", [
    (True, "user_allowed", "user_allowed"),
    (False, "user_hidden", "user_hidden"),
])
def test_warning_flow(db, user, allow, status, event):
    msg = crud.record_moderation_result(db, user.id, gmail_message_id="w", sender="a@example.com",
                                        exempted=False, toxicity_score=0.4, model_version="v")
    assert msg.status == "warned"
    crud.apply_warning_decision(db, user.id, msg.id, allow=allow)
    assert crud.get_message(db, msg.id).status == status
    assert crud.list_logs(db, user.id, message_id=msg.id)[0].event == event


def test_warning_decision_rejected_for_non_warned_and_other_users(db, user, other_user):
    restricted = crud.record_moderation_result(db, user.id, gmail_message_id="h", sender="a@example.com",
                                               exempted=False, toxicity_score=0.9, model_version="v")
    with pytest.raises(crud.InvalidStateError):
        crud.apply_warning_decision(db, user.id, restricted.id, allow=True)
    warned = crud.record_moderation_result(db, user.id, gmail_message_id="w2", sender="a@example.com",
                                           exempted=False, toxicity_score=0.4, model_version="v")
    with pytest.raises(crud.NotFoundError):
        crud.apply_warning_decision(db, other_user.id, warned.id, allow=True)
