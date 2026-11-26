import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DATABASE_URL", "sqlite://")  # never touch a real DB file in tests
os.environ.setdefault("GMAIL_MODE", "mock")
os.environ.setdefault("MODEL_MODE", "mock")
os.environ.setdefault("DEV_LOGIN", "true")
os.environ.setdefault("SESSION_SECRET", "test-secret")


@pytest.fixture()
def db():
    from sqlalchemy.orm import sessionmaker

    from backend.database.connection import Base, init_db, make_engine

    engine = make_engine("sqlite://")
    init_db(engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def user(db):
    from backend.database import crud

    return crud.get_or_create_user(db, "owner@example.com", "Owner")


@pytest.fixture()
def other_user(db):
    from backend.database import crud

    return crud.get_or_create_user(db, "someone.else@example.com", "Other")


@pytest.fixture()
def moderator(db):
    from backend.database import crud
    from backend.database.constants import UserRole

    return crud.get_or_create_user(db, "mod@example.com", "Mod", role=UserRole.MODERATOR)
