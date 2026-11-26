"""Google OAuth and session endpoints."""

import logging
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import crud
from backend.database.connection import get_db
from backend.database.constants import UserRole
from backend.deps import get_current_user
from backend.database.models import User
from backend.services import gmail_service

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger(__name__)


def _role_for(email: str) -> UserRole:
    return UserRole.MODERATOR if email.lower() in settings.moderator_emails else UserRole.USER


def _frontend_redirect(error: str = None) -> RedirectResponse:
    url = f"{settings.frontend_url}/gmail"
    if error:
        url += "?" + urlencode({"error": error})
    return RedirectResponse(url, status_code=302)


@router.get("/google")
def start_oauth(request: Request):
    if not settings.google_configured:
        raise HTTPException(503, "Google OAuth is not configured (set GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET)")
    auth = gmail_service.build_auth_url()
    request.session["oauth_state"] = auth["state"]
    request.session["oauth_verifier"] = auth["code_verifier"]
    return RedirectResponse(auth["url"], status_code=302)


@router.get("/google/callback")
def oauth_callback(request: Request, code: str = None, state: str = None, error: str = None,
                   db: Session = Depends(get_db)):
    if error:  # e.g. access_denied when the user clicks Cancel
        return _frontend_redirect(error)
    expected = request.session.pop("oauth_state", None)
    verifier = request.session.pop("oauth_verifier", "")
    if not code or not state or state != expected:
        return _frontend_redirect("invalid_state")
    try:
        result = gmail_service.exchange_code(code, state, verifier)
    except Exception:  # noqa: BLE001 — never leak token details to the browser
        log.exception("OAuth code exchange failed")
        return _frontend_redirect("token_exchange_failed")

    user = crud.get_or_create_user(db, result["email"])
    if _role_for(user.email) == UserRole.MODERATOR and user.role != UserRole.MODERATOR.value:
        crud.set_user_role(db, user.id, UserRole.MODERATOR)
    crud.save_oauth_token(db, user.id, result["token_json"])
    crud.set_gmail_connected(db, user.id, True)
    request.session["user_id"] = user.id
    return _frontend_redirect()


@router.get("/status")
def auth_status(request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    user = None
    if user_id:
        try:
            user = crud.get_user(db, user_id)
        except crud.NotFoundError:
            request.session.clear()
    if user is None:
        return {"connected": False, "email": None, "role": None, "display_name": None, "signed_in": False,
                "dev_login": settings.dev_login}
    return {"connected": user.gmail_connected, "email": user.email, "role": user.role,
            "display_name": user.display_name, "signed_in": True, "dev_login": settings.dev_login}


@router.post("/disconnect")
def disconnect(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    crud.delete_oauth_token(db, user.id)
    crud.set_gmail_connected(db, user.id, False)
    return {"connected": False}


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"signed_in": False}


class DevLoginIn(BaseModel):
    email: str = "demo.user@example.com"
    role: UserRole = UserRole.USER
    connect_gmail: bool = True


@router.post("/dev-login", include_in_schema=False)
def dev_login(body: DevLoginIn, request: Request, db: Session = Depends(get_db)):
    """Local development only (DEV_LOGIN=true): sign in without Google."""
    if not settings.dev_login:
        raise HTTPException(404, "Not found")
    user = crud.get_or_create_user(db, body.email)
    crud.set_user_role(db, user.id, body.role)
    crud.set_gmail_connected(db, user.id, body.connect_gmail)
    request.session["user_id"] = user.id
    return {"user_id": user.id, "email": user.email, "role": body.role.value}
