"""HTTP-level tests of the FastAPI app (mock Gmail + mock classifier, in-memory DB)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from backend.database.connection import Base, get_db, init_db, make_engine
from backend.deps import classifier_dependency
from backend.main import app
from backend.services.gmail_service import extract_body, parse_gmail_message
from pipeline_stub import CountingClassifier


@pytest.fixture()
def client():
    engine = make_engine("sqlite://")
    init_db(engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)

    def _db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    clf = CountingClassifier({"idiot": 0.66, "dumb": 0.41, "abusive": 0.93, "garbage": 0.55})
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[classifier_dependency] = lambda: clf
    with TestClient(app) as c:
        c.classifier = clf
        yield c
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)


def login(c, email="demo.user@example.com", role="user", connect=True):
    r = c.post("/auth/dev-login", json={"email": email, "role": role, "connect_gmail": connect})
    assert r.status_code == 200, r.text
    return r.json()


def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["model"]["mode"] == "mock" and body["gmail_mode"] == "mock"


def test_requires_login(client):
    assert client.get("/messages").status_code == 401
    status = client.get("/auth/status").json()
    assert status["signed_in"] is False
    assert status["dev_login"] is True  # conftest enables DEV_LOGIN so the UI can offer demo sign-in


def test_full_flow(client):
    login(client)
    assert client.get("/auth/status").json()["connected"] is True

    prefs = client.put("/preferences", json={"preferences": [
        {"sender_email": "Best.Friend@example.com", "display_name": "Best Friend", "detection_enabled": False}]})
    assert prefs.status_code == 200 and prefs.json()[0]["sender_email"] == "best.friend@example.com"

    sync = client.post("/messages/sync").json()
    assert sync == {"processed": 6, "skipped_duplicates": 0, "errors": 0}
    assert client.post("/messages/sync").json()["skipped_duplicates"] == 6  # no reprocessing
    assert len(client.classifier.calls) == 5  # exempt sender bypassed the model

    stats = client.get("/messages/stats").json()
    assert stats["processed"] == 6 and stats["exempted"] == 1

    msgs = client.get("/messages").json()
    exempt = next(m for m in msgs if m["sender_email"] == "best.friend@example.com")
    assert exempt["toxicity_score"] is None and exempt["status"] == "allowed"

    warned = client.get("/messages", params={"status": "warned"}).json()[0]
    r = client.post(f"/messages/{warned['id']}/warning-decision", json={"allow": False})
    assert r.status_code == 200 and r.json()["status"] == "user_hidden"

    logs = client.get("/moderation/logs").json()
    assert {"classified", "bypassed", "user_hidden"} <= {entry["event"] for entry in logs}


def test_moderate_endpoint(client):
    login(client)
    r = client.post("/moderate", json={"text": "you idiot"})
    assert r.json()["severity"] == "medium" and r.json()["action"] == "review"
    client.put("/preferences", json={"preferences": [{"sender_email": "pal@example.com", "detection_enabled": False}]})
    r = client.post("/moderate", json={"text": "you idiot", "sender": "Pal <pal@example.com>"})
    assert r.json()["exempted"] is True and r.json()["toxicity_score"] is None
    assert client.post("/moderate", json={"text": ""}).status_code == 422


def test_review_is_moderator_only_and_decisions_persist(client):
    login(client)
    client.post("/messages/sync")
    assert client.get("/review/queue").status_code == 403

    login(client, "mod@example.com", role="moderator")
    queue = client.get("/review/queue").json()
    assert len(queue) == 2 and queue[0]["message"]["status"] == "pending_review"  # no exemptions here
    assert queue[0]["created_at"].endswith("Z") or queue[0]["created_at"].endswith("+00:00")
    rid = queue[0]["id"]
    r = client.post(f"/review/{rid}/decision", json={"decision": "rejected", "note": "abusive"})
    assert r.status_code == 200 and r.json()["message"]["status"] == "rejected"
    assert client.post(f"/review/{rid}/decision", json={"decision": "approved"}).status_code == 409
    assert client.post("/review/999/decision", json={"decision": "approved"}).status_code == 404
    assert client.post(f"/review/{rid}/decision", json={"decision": "pending"}).status_code == 422
    assert client.get("/review/history").json()[0]["decision_note"] == "abusive"


def test_sync_requires_connected_gmail(client):
    login(client, connect=False)
    r = client.post("/messages/sync")
    assert r.status_code == 401 and r.json()["reauth_required"] is True


def test_disconnect(client):
    login(client)
    assert client.post("/auth/disconnect").json() == {"connected": False}
    assert client.get("/auth/status").json()["connected"] is False


def test_cors_allows_frontend_with_credentials(client):
    r = client.options("/messages", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert r.headers["access-control-allow-credentials"] == "true"


def test_oauth_start_without_credentials_is_503(client):
    assert client.get("/auth/google", follow_redirects=False).status_code == 503


def test_oauth_callback_error_redirects_to_frontend(client):
    r = client.get("/auth/google/callback?error=access_denied", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].endswith("/gmail?error=access_denied")
    r = client.get("/auth/google/callback?code=x&state=forged", follow_redirects=False)
    assert r.headers["location"].endswith("error=invalid_state")


# ---- Gmail payload parsing -------------------------------------------------------
def _b64(s):
    import base64
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def test_parse_multipart_prefers_plain_text_and_strips_quotes():
    raw = {
        "id": "abc", "threadId": "t1", "internalDate": "1700000000000",
        "payload": {
            "mimeType": "multipart/alternative",
            "headers": [{"name": "From", "value": "Bob <bob@example.com>"}, {"name": "Subject", "value": "Hi"}],
            "parts": [
                {"mimeType": "text/plain", "body": {"data": _b64("Hello there\n\nOn Mon, X wrote:\n> old stuff")}},
                {"mimeType": "text/html", "body": {"data": _b64("<p>Hello <b>there</b></p>")}},
                {"mimeType": "application/pdf", "filename": "a.pdf", "body": {"attachmentId": "z"}},
            ],
        },
    }
    msg = parse_gmail_message(raw)
    assert msg["sender"] == "Bob <bob@example.com>" and msg["subject"] == "Hi"
    assert msg["body"] == "Hello there" and msg["received_at"].year == 2023


def test_html_only_body_is_converted_to_text():
    payload = {"mimeType": "text/html", "body": {"data": _b64(
        "<html><head><style>p{}</style></head><body><p>You are</p><p>a &amp; b</p><script>x()</script></body></html>")}}
    assert extract_body(payload) == "You are\na & b"
