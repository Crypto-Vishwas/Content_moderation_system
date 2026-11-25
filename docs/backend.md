# Backend — FastAPI + Gmail (Member 2)

## Run locally

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -r ml/requirements.txt          # only for MODEL_MODE=real
cp .env.example .env                        # then edit .env
python -m backend.database.init_db          # create tables (add --seed for demo data)
uvicorn backend.main:app --reload --port 8000
```

- API docs (try every endpoint): http://localhost:8000/docs
- Health: http://localhost:8000/health. It reports `degraded` if the model cannot load.

### Modes

| Variable | Values | Use |
|---|---|---|
| `MODEL_MODE` | `real` / `mock` | `real` loads `ml/saved_model`; `mock` is a keyword scorer for demos without the model |
| `GMAIL_MODE` | `google` / `mock` | `google` uses the Gmail API; `mock` uses the demo inbox in `tests/fixtures/sample_messages.json` |
| `DEV_LOGIN` | `true` / `false` | `true` enables `POST /auth/dev-login` (sign in without Google). **Local only.** |

Fastest demo without Google or a trained model: `MODEL_MODE=mock GMAIL_MODE=mock DEV_LOGIN=true`.
Then `POST /auth/dev-login` with `{"email": "you@example.com", "role": "moderator"}` from `/docs`.

## Google Cloud setup (for GMAIL_MODE=google)

1. Go to https://console.cloud.google.com, create a project, and enable the **Gmail API**.
2. **OAuth consent screen**: choose External, keep it in Testing mode, and add the team's **test Gmail account** under *Test users*.
   Scopes: `openid`, `userinfo.email`, `gmail.readonly`. The app only reads mail.
3. **Credentials → Create OAuth client ID → Web application**.
   Authorized redirect URI: `http://localhost:8000/auth/google/callback`.
4. Put the client ID and secret into `.env` (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`) and set `GMAIL_MODE=google`.
5. Add the moderator account(s) to `MODERATOR_EMAILS`.
6. Set `SESSION_SECRET` to a random value:
   `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`.

Never commit `.env`, client secret JSON files or the database. OAuth tokens live in the `oauth_tokens` table
of the local, git-ignored SQLite file.

## Pipeline

`POST /messages/sync` → list recent inbox IDs (`GMAIL_QUERY`, paginated, max `SYNC_MAX_MESSAGES`) →
skip IDs already stored → fetch and extract sender, subject and text (text/plain is preferred, HTML is converted
to text, quoted replies and attachments are dropped) → **exempt sender? store with a null score and skip the model** →
otherwise score `subject + body` with `predict_toxicity_long` → severity/action → store the message, log entry
and review item in one transaction.

- One failing message is logged (`processing_error`) and the sync continues. It is retried on the next sync.
- Expired or revoked Google access returns **401** with `reauth_required: true`, and the frontend asks the user to reconnect.
- Expired access tokens are refreshed automatically. Gmail 429/5xx errors are retried with backoff.

## Endpoints

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/health` | — | model + Gmail status |
| GET | `/auth/google` | — | redirects to Google |
| GET | `/auth/google/callback` | — | sets the session cookie, redirects to `FRONTEND_URL/gmail` (`?error=` on failure) |
| GET | `/auth/status` | — | `{signed_in, connected, email, role, display_name}` |
| POST | `/auth/disconnect` | user | deletes stored tokens |
| POST | `/auth/logout` | — | clears the session |
| GET | `/messages?status=&severity=&limit=&offset=` | user | `MessageOut[]` |
| GET | `/messages/stats` | user | dashboard counts |
| POST | `/messages/sync` | user | `{processed, skipped_duplicates, errors}` |
| POST | `/messages/{id}/warning-decision` | user | `{allow}`, only for `warned` messages |
| POST | `/moderate` | user | `{text, sender?}`, scored but not stored |
| GET / PUT | `/preferences` | user | contact exemptions; PUT replaces the whole list |
| GET | `/review/queue` | moderator | pending items with the message |
| GET | `/review/history` | moderator | decided items |
| POST | `/review/{id}/decision` | moderator | `{decision: approved/rejected, note?}`, one decision only |
| GET | `/moderation/logs?event=&message_id=` | user | own logs; moderators see all |

Errors are always `{"detail": "..."}` with status 401 (not signed in / reconnect Gmail), 403 (moderators only),
404, 409 (already decided / wrong state), 422 (invalid input), 502 (Gmail API failure) or 503 (model unavailable).

Sessions use a signed cookie (`SessionMiddleware`). CORS allows `CORS_ORIGINS` with credentials, so the
React app on `localhost:5173` can call the API.

## Tests

`pytest` runs everything with an in-memory database, the mock Gmail inbox and a fake classifier.
`tests/test_api.py` covers the HTTP endpoints, auth and role checks, CORS, OAuth error redirects and Gmail payload parsing.
