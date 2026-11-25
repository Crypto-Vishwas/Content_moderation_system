"""Gmail API access: OAuth flow, listing new messages, and extracting sender/subject/text.

Two clients share one interface (``list_message_ids()`` / ``get_message(id)``):

* ``GoogleGmailClient`` — real Gmail API with automatic token refresh.
* ``MockGmailClient``   — serves ``tests/fixtures/sample_messages.json`` (GMAIL_MODE=mock).

``get_message`` returns a plain dict::

    {"id", "thread_id", "sender", "subject", "body", "received_at"}
"""

import base64
import html
import json
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Dict, List, Optional

from backend.config import GMAIL_SCOPES, settings

FIXTURE = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "sample_messages.json"


class GmailAPIError(Exception):
    """Any failure talking to Gmail (network, HTTP error, revoked token)."""

    def __init__(self, message: str, status: Optional[int] = None, reauth_required: bool = False):
        super().__init__(message)
        self.status = status
        self.reauth_required = reauth_required


class GmailNotConnectedError(GmailAPIError):
    def __init__(self, message: str = "Gmail is not connected. Connect your account first."):
        super().__init__(message, status=401, reauth_required=True)


# ---- body extraction ---------------------------------------------------------
class _TextExtractor(HTMLParser):
    _SKIP = {"script", "style", "head", "title"}
    _BREAK = {"br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skip += 1
        elif tag in self._BREAK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self._SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(markup)
        parser.close()
    except Exception:  # malformed HTML: fall back to stripping tags
        return re.sub(r"<[^>]+>", " ", html.unescape(markup))
    return "".join(parser.parts)


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def _strip_quoted_reply(text: str) -> str:
    """Drop quoted history ('On ... wrote:' and '>' lines) so old mail is not re-scored."""
    lines = []
    for line in text.splitlines():
        if re.match(r"^\s*On .+ wrote:\s*$", line):
            break
        if line.lstrip().startswith(">"):
            continue
        lines.append(line)
    return "\n".join(lines)


def extract_body(payload: Dict) -> str:
    """Prefer text/plain; fall back to text/html converted to text. Attachments are ignored."""
    plain: List[str] = []
    htmls: List[str] = []

    def walk(part: Dict):
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if part.get("filename"):
            return
        if data and mime == "text/plain":
            plain.append(_decode(data))
        elif data and mime == "text/html":
            htmls.append(_decode(data))
        for sub in part.get("parts", []) or []:
            walk(sub)

    walk(payload)
    text = "\n".join(plain) if plain else "\n".join(html_to_text(h) for h in htmls)
    text = _strip_quoted_reply(text)
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", text)).strip()


def parse_gmail_message(raw: Dict) -> Dict:
    headers = {h["name"].lower(): h["value"] for h in raw.get("payload", {}).get("headers", [])}
    received_at = None
    if raw.get("internalDate"):
        received_at = datetime.fromtimestamp(int(raw["internalDate"]) / 1000, tz=timezone.utc)
    elif headers.get("date"):
        try:
            received_at = parsedate_to_datetime(headers["date"])
        except (TypeError, ValueError):
            pass
    return {
        "id": raw["id"],
        "thread_id": raw.get("threadId"),
        "sender": headers.get("from", ""),
        "subject": headers.get("subject"),
        "body": extract_body(raw.get("payload", {})),
        "received_at": received_at,
    }


# ---- OAuth -------------------------------------------------------------------
def _client_config() -> Dict:
    return {
        "web": {
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [settings.google_redirect_uri],
        }
    }


def _flow(state: Optional[str] = None):
    from google_auth_oauthlib.flow import Flow

    flow = Flow.from_client_config(_client_config(), scopes=GMAIL_SCOPES, state=state)
    flow.redirect_uri = settings.google_redirect_uri
    return flow


def build_auth_url() -> Dict[str, str]:
    """Returns {"url", "state", "code_verifier"}; store state + verifier in the session."""
    flow = _flow()
    url, state = flow.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true")
    return {"url": url, "state": state, "code_verifier": getattr(flow, "code_verifier", None) or ""}


def exchange_code(code: str, state: str, code_verifier: str = "") -> Dict:
    """Exchange the callback code. Returns {"email", "token_json"}."""
    flow = _flow(state=state)
    if code_verifier:
        flow.code_verifier = code_verifier
    flow.fetch_token(code=code)
    creds = flow.credentials
    from google.auth.transport.requests import Request
    from google.oauth2 import id_token

    info = id_token.verify_oauth2_token(creds.id_token, Request(), settings.google_client_id)
    if not info.get("email_verified", False):
        raise GmailAPIError("Google account e-mail is not verified", status=403)
    return {"email": info["email"].lower(), "token_json": creds.to_json()}


# ---- clients -----------------------------------------------------------------
class GoogleGmailClient:
    def __init__(self, token_json: str, on_token_refresh: Optional[Callable[[str], None]] = None,
                 query: Optional[str] = None, max_messages: Optional[int] = None):
        from google.auth.exceptions import RefreshError
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = Credentials.from_authorized_user_info(json.loads(token_json), GMAIL_SCOPES)
        if not creds.valid:
            if not creds.refresh_token:
                raise GmailNotConnectedError("Gmail session expired. Please connect again.")
            try:
                creds.refresh(Request())
            except RefreshError as exc:
                raise GmailNotConnectedError("Gmail access was revoked or expired. Please connect again.") from exc
            if on_token_refresh:
                on_token_refresh(creds.to_json())
        self._service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        self.query = query or settings.gmail_query
        self.max_messages = max_messages or settings.sync_max_messages

    def _call(self, request):
        from googleapiclient.errors import HttpError

        try:
            return request.execute(num_retries=2)  # retries 429/5xx with backoff
        except HttpError as exc:
            status = getattr(exc.resp, "status", None)
            raise GmailAPIError(f"Gmail API error {status}: {exc.reason}", status=status,
                                reauth_required=status in (401, 403)) from exc
        except OSError as exc:
            raise GmailAPIError(f"Network error talking to Gmail: {exc}") from exc

    def list_message_ids(self) -> List[str]:
        ids: List[str] = []
        page_token = None
        while len(ids) < self.max_messages:
            resp = self._call(self._service.users().messages().list(
                userId="me", q=self.query, pageToken=page_token,
                maxResults=min(100, self.max_messages - len(ids)),
            ))
            ids.extend(m["id"] for m in resp.get("messages", []))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return ids

    def get_message(self, msg_id: str) -> Dict:
        raw = self._call(self._service.users().messages().get(userId="me", id=msg_id, format="full"))
        return parse_gmail_message(raw)


class MockGmailClient:
    """Serves the demo fixture as if it were an inbox (GMAIL_MODE=mock)."""

    def __init__(self, fixture: Path = FIXTURE):
        data = json.loads(Path(fixture).read_text())
        self._messages = {
            m["gmail_message_id"]: {
                "id": m["gmail_message_id"], "thread_id": None, "sender": m["sender"],
                "subject": m.get("subject"), "body": m.get("body", ""), "received_at": None,
            }
            for m in data["messages"]
        }

    def list_message_ids(self) -> List[str]:
        return list(self._messages)

    def get_message(self, msg_id: str) -> Dict:
        if msg_id not in self._messages:
            raise GmailAPIError(f"message {msg_id} not found", status=404)
        return dict(self._messages[msg_id])
