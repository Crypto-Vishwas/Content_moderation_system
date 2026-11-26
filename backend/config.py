"""Settings loaded from environment variables (and a local ``.env`` file).

See ``.env.example`` at the repository root for every variable.
"""

import os
from dataclasses import dataclass, field
from typing import List

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional
    pass


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _list(name: str) -> List[str]:
    return [x.strip().lower() for x in os.getenv(name, "").split(",") if x.strip()]


@dataclass(frozen=True)
class Settings:
    app_name: str = "Real-Time Content Moderation API"
    frontend_url: str = field(default_factory=lambda: os.getenv("FRONTEND_URL", "http://localhost:5173"))
    cors_origins: List[str] = field(
        default_factory=lambda: _list("CORS_ORIGINS") or ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    session_secret: str = field(default_factory=lambda: os.getenv("SESSION_SECRET", "dev-only-change-me"))
    https_only_cookies: bool = field(default_factory=lambda: _bool("HTTPS_ONLY_COOKIES", False))

    # Google OAuth / Gmail
    google_client_id: str = field(default_factory=lambda: os.getenv("GOOGLE_CLIENT_ID", ""))
    google_client_secret: str = field(default_factory=lambda: os.getenv("GOOGLE_CLIENT_SECRET", ""))
    google_redirect_uri: str = field(
        default_factory=lambda: os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8000/auth/google/callback")
    )
    # "google" = real Gmail API, "mock" = fixture messages (no Google account needed)
    gmail_mode: str = field(default_factory=lambda: os.getenv("GMAIL_MODE", "mock").lower())
    gmail_query: str = field(default_factory=lambda: os.getenv("GMAIL_QUERY", "in:inbox newer_than:7d"))
    sync_max_messages: int = field(default_factory=lambda: int(os.getenv("SYNC_MAX_MESSAGES", "50")))

    # Model: "real" = ml/saved_model via ml.inference, "mock" = keyword scorer for demos/tests
    model_mode: str = field(default_factory=lambda: os.getenv("MODEL_MODE", "real").lower())

    # Users whose e-mail is listed here get the moderator role on login.
    moderator_emails: List[str] = field(default_factory=lambda: _list("MODERATOR_EMAILS"))

    # Enables POST /auth/dev-login (sign in without Google). Never enable in production.
    dev_login: bool = field(default_factory=lambda: _bool("DEV_LOGIN", False))

    @property
    def google_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)


settings = Settings()

# Read-only Gmail access is enough: actions (warn/review/restrict) happen in this app, not in Gmail.
GMAIL_SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/gmail.readonly",
]
