"""Shared FastAPI dependencies: database session, current user, moderator guard, Gmail client."""

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import crud
from backend.database.connection import get_db
from backend.database.constants import UserRole
from backend.database.models import User
from backend.services.gmail_service import GmailNotConnectedError, GoogleGmailClient, MockGmailClient
from backend.services.moderation_service import get_classifier


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    user_id = request.session.get("user_id")
    if not user_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    try:
        return crud.get_user(db, user_id)
    except crud.NotFoundError:
        request.session.clear()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired; sign in again")


def require_moderator(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRole.MODERATOR.value:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Moderators only")
    return user


def get_gmail_client(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if settings.gmail_mode == "mock":
        if not user.gmail_connected:
            raise GmailNotConnectedError()
        return MockGmailClient()
    token = crud.get_oauth_token(db, user.id)
    if not token or not user.gmail_connected:
        raise GmailNotConnectedError()
    return GoogleGmailClient(token, on_token_refresh=lambda t: crud.save_oauth_token(db, user.id, t))


def classifier_dependency():
    return get_classifier()
