"""Create tables and optionally load demo data.

    python -m backend.database.init_db            # create tables in $DATABASE_URL
    python -m backend.database.init_db --seed     # + demo user, moderator, preferences, messages
    python -m backend.database.init_db --reset --seed   # drop everything first (local dev only!)

Seed scores are fixed fake values for UI demos, not model output.
"""

import argparse
import json
from pathlib import Path

from backend.database import crud
from backend.database.connection import Base, SessionLocal, engine, init_db
from backend.database.constants import UserRole

FIXTURE = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "sample_messages.json"


def seed(db, fixture_path: Path = FIXTURE) -> dict:
    data = json.loads(fixture_path.read_text())
    user = crud.get_or_create_user(db, data["user"]["email"], data["user"].get("display_name"))
    crud.get_or_create_user(db, data["moderator"]["email"], data["moderator"].get("display_name"),
                            role=UserRole.MODERATOR)
    for p in data["preferences"]:
        crud.upsert_preference(db, user.id, p["sender_email"], p["detection_enabled"], p.get("display_name"))
    created = 0
    for m in data["messages"]:
        if crud.message_exists(db, user.id, m["gmail_message_id"]):
            continue
        exempt = crud.is_sender_exempt(db, user.id, m["sender"])
        crud.record_moderation_result(
            db, user.id,
            gmail_message_id=m["gmail_message_id"], sender=m["sender"], subject=m.get("subject"),
            body=m.get("body"), exempted=exempt,
            toxicity_score=None if exempt else m["demo_score"],
            model_version=None if exempt else "demo-fixture",
        )
        created += 1
    return {"user_id": user.id, "messages_created": created}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", action="store_true")
    parser.add_argument("--reset", action="store_true", help="DROP all tables first (dev only)")
    args = parser.parse_args(argv)

    if args.reset:
        from backend.database import models  # noqa: F401

        Base.metadata.drop_all(bind=engine)
    init_db()
    print(f"Tables ready at {engine.url}")
    if args.seed:
        with SessionLocal() as db:
            print(seed(db))


if __name__ == "__main__":
    main()
