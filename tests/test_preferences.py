import pytest
from sqlalchemy.exc import IntegrityError

from backend.database import crud
from backend.database.models import ContactPreference
from backend.database.schemas import PreferenceIn, PreferenceOut


def test_add_and_list_preference_normalises_email(db, user):
    crud.upsert_preference(db, user.id, "  Friend@Example.COM ", detection_enabled=False, display_name="Friend")
    prefs = crud.list_preferences(db, user.id)
    assert [(p.sender_email, p.detection_enabled) for p in prefs] == [("friend@example.com", False)]
    assert PreferenceOut.model_validate(prefs[0]).sender_email == "friend@example.com"


def test_upsert_does_not_duplicate_user_sender(db, user):
    crud.upsert_preference(db, user.id, "a@example.com", True)
    crud.upsert_preference(db, user.id, "A@example.com", False)
    prefs = crud.list_preferences(db, user.id)
    assert len(prefs) == 1 and prefs[0].detection_enabled is False


def test_unique_constraint_enforced_at_db_level(db, user):
    db.add(ContactPreference(user_id=user.id, sender_email="x@example.com"))
    db.add(ContactPreference(user_id=user.id, sender_email="x@example.com"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_enable_disable_and_delete(db, user):
    crud.upsert_preference(db, user.id, "b@example.com", True)
    assert not crud.is_sender_exempt(db, user.id, "b@example.com")
    crud.set_detection_enabled(db, user.id, "b@example.com", False)
    assert crud.is_sender_exempt(db, user.id, "b@example.com")
    crud.delete_preference(db, user.id, "b@example.com")
    assert crud.list_preferences(db, user.id) == []
    with pytest.raises(crud.NotFoundError):
        crud.delete_preference(db, user.id, "b@example.com")


def test_exemptions_are_scoped_per_user(db, user, other_user):
    crud.upsert_preference(db, user.id, "shared@example.com", detection_enabled=False)
    assert crud.is_sender_exempt(db, user.id, "shared@example.com")
    assert not crud.is_sender_exempt(db, other_user.id, "shared@example.com")
    crud.upsert_preference(db, other_user.id, "shared@example.com", detection_enabled=True)
    assert len(crud.list_preferences(db, user.id)) == 1


def test_exempt_check_parses_from_header_and_unknown_senders(db, user):
    crud.upsert_preference(db, user.id, "mom@example.com", detection_enabled=False)
    assert crud.is_sender_exempt(db, user.id, '"Mom" <MOM@example.com>')
    assert not crud.is_sender_exempt(db, user.id, "stranger@example.com")
    assert not crud.is_sender_exempt(db, user.id, "not-an-address")


def test_replace_preferences_put_semantics(db, user):
    crud.upsert_preference(db, user.id, "old@example.com", False)
    crud.upsert_preference(db, user.id, "keep@example.com", True)
    result = crud.replace_preferences(db, user.id, [
        {"sender_email": "keep@example.com", "detection_enabled": False},
        {"sender_email": "new@example.com", "detection_enabled": True},
    ])
    assert {(p.sender_email, p.detection_enabled) for p in result} == {
        ("keep@example.com", False), ("new@example.com", True)}


def test_invalid_email_rejected(db, user):
    with pytest.raises(ValueError):
        crud.upsert_preference(db, user.id, "nope", True)
    with pytest.raises(ValueError):
        PreferenceIn(sender_email="also nope")


def test_preference_for_unknown_user(db):
    with pytest.raises(crud.NotFoundError):
        crud.upsert_preference(db, 9999, "a@example.com", True)
