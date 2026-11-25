"""FastAPI application.

    uvicorn backend.main:app --reload --port 8000

Interactive API docs: http://localhost:8000/docs
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.sessions import SessionMiddleware

from backend.config import settings
from backend.database import crud
from backend.database.connection import init_db
from backend.routes import auth, gmail, moderation, review
from backend.services.gmail_service import GmailAPIError
from backend.services.moderation_service import ModelUnavailableError, model_status

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("backend")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if settings.session_secret == "dev-only-change-me":
        log.warning("SESSION_SECRET is the development default — set a random value in .env")
    if settings.dev_login:
        log.warning("DEV_LOGIN is enabled — anyone can sign in as any user. Local development only.")
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret,
    same_site="lax",
    https_only=settings.https_only_cookies,
    max_age=7 * 24 * 3600,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type"],
)

for router in (auth.router, gmail.router, moderation.router, review.router):
    app.include_router(router)


# ---- error mapping (stable JSON: {"detail": "..."}) ----------------------------
def _err(status: int, detail: str, **extra) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail, **extra})


@app.exception_handler(crud.NotFoundError)
async def _not_found(_r: Request, exc):
    return _err(404, str(exc))


@app.exception_handler(crud.InvalidStateError)
async def _invalid_state(_r: Request, exc):
    return _err(409, str(exc))


@app.exception_handler(crud.DuplicateMessageError)
async def _duplicate(_r: Request, exc):
    return _err(409, f"message {exc} already processed")


@app.exception_handler(crud.PermissionDeniedError)
async def _forbidden(_r: Request, exc):
    return _err(403, str(exc))


@app.exception_handler(ValueError)
async def _value_error(_r: Request, exc):
    return _err(422, str(exc))


@app.exception_handler(GmailAPIError)
async def _gmail_error(_r: Request, exc: GmailAPIError):
    if exc.reauth_required:
        return _err(401, str(exc), reauth_required=True)
    return _err(502, str(exc))


@app.exception_handler(ModelUnavailableError)
async def _model_error(_r: Request, exc):
    return _err(503, f"Toxicity model unavailable: {exc}")


# ---- health -------------------------------------------------------------------
@app.get("/health", tags=["health"])
def health():
    model = model_status()
    return {
        "status": "ok" if model.get("loaded") else "degraded",
        "model": model,
        "gmail_mode": settings.gmail_mode,
        "google_oauth_configured": settings.google_configured,
    }
