# Database, testing & integration (Member 4)

SQLite via SQLAlchemy 2.0. Code lives in `backend/database/`.

## Quick start

```bash
pip install -r requirements.txt
cp .env.example .env
python -m backend.database.init_db --seed   # creates moderation.db with demo data
pytest                                       # runs all tests (in-memory DB)
```

`--reset` drops all tables first (local dev only).

## Schema

| Table | Key columns | Notes |
|---|---|---|
| `users` | `email` (unique), `role` (`user`/`moderator`), `gmail_connected`, `last_history_id` | `last_history_id` = Gmail sync cursor |
| `contact_preferences` | `user_id`, `sender_email`, `detection_enabled` | **unique (user_id, sender_email)**; `detection_enabled=false` ⇒ sender exempt; e-mails stored lower-case |
| `messages` | `user_id`, `gmail_message_id`, `sender_email`, `subject`, `snippet`, `exempted`, `toxicity_score`, `model_version`, `severity`, `action`, `status` | **unique (user_id, gmail_message_id)** prevents reprocessing; score & model_version are NULL when exempted (DB check constraint) |
| `moderation_logs` | `message_id`, `event`, score/severity/action snapshot, `actor_id`, `details`, `created_at` | append-only audit trail |
| `review_queue` | `message_id` (unique), `status`, `reviewer_id`, `decision_note`, `decided_at` | one review per message, one decision per review |

Data minimisation: the e-mail body is never stored, only a ≤200-char `snippet`
(configurable, or disabled with `STORE_SNIPPETS=false`).

## Shared vocabulary (`backend/database/constants.py`)

| Score | Severity | Action | Initial message status |
|---|---|---|---|
| exempt sender (NULL) | `bypassed` | `allow` | `allowed` |
| `< 0.30` | `safe` | `allow` | `allowed` |
| `0.30 – <0.50` | `low` | `warn` | `warned` → `user_allowed` / `user_hidden` |
| `0.50 – <0.80` | `medium` | `review` | `pending_review` → `approved` / `rejected` |
| `≥ 0.80` | `high` | `restrict` | `restricted` |

Thresholds are overridable via `THRESHOLD_LOW/MEDIUM/HIGH`. Log events:
`classified, bypassed, user_allowed, user_hidden, review_approved, review_rejected, processing_error`.

## Functions for the backend (`backend/database/crud.py`)

| Endpoint | Function(s) |
|---|---|
| `GET /preferences` | `list_preferences(db, user_id)` |
| `PUT /preferences` | `replace_preferences(db, user_id, items)` (also `upsert_preference`, `set_detection_enabled`, `delete_preference`) |
| pipeline: exemption check | `is_sender_exempt(db, user_id, from_header)` |
| pipeline: duplicate check | `message_exists(db, user_id, gmail_id)` |
| pipeline: store decision | `record_moderation_result(...)` — message + log (+ review item) in one transaction |
| pipeline: Gmail error | `log_processing_error(db, user_id, details, gmail_message_id)` |
| `GET /messages` | `list_messages(db, user_id, status=, severity=, limit=, offset=)` |
| dashboard counts | `dashboard_counts(db, user_id)` |
| warning modal | `apply_warning_decision(db, user_id, message_id, allow)` |
| `GET /review/queue` | `list_review_queue(db)`; history: `list_review_history(db)` |
| `POST /review/{id}/decision` | `decide_review(db, review_id, reviewer_id, decision, note)` |
| `GET /moderation/logs` | `list_logs(db, user_id, event=, message_id=)` |
| OAuth callback | `get_or_create_user`, `set_gmail_connected` |

Use `get_db` from `backend/database/connection.py` as the FastAPI dependency
and call `init_db()` on startup. Pydantic response models are in `schemas.py`.

Error mapping: `NotFoundError`→404, `DuplicateMessageError`→409 (or skip),
`InvalidStateError`→409, `PermissionDeniedError`→403, `ValueError`→422.

## Tests

| File | Covers |
|---|---|
| `test_preferences.py` | CRUD, normalisation, unique user/sender, per-user scoping, From-header parsing |
| `test_moderation.py` | threshold boundaries (0.2999/0.30/0.4999/0.50/0.7999/0.80…), routing, exempt ⇒ no inference + NULL score, dashboard counts |
| `test_review.py` | review queue, approve/reject persistence, single decision, moderator-only, warning Allow/Hide flow |
| `test_gmail_mock.py` | pagination, duplicate IDs, no reprocessing on re-sync, Gmail list/get failures logged and retried |
| `test_integration.py` | full fixture workflow, idempotent seeding, exemption toggling, real-model test (auto-skipped without checkpoint) |
| `test_ml_pipeline.py` | ML data pipeline (on `feature/ml-model`) |

`tests/pipeline_stub.py` is a reference implementation of the pipeline
contract. When `backend/services/moderation_service.py` lands, point the
stub's `process_message` / `sync_mailbox` at it so the same tests exercise the
real service.

## Secrets hygiene

`.env`, `token.json`, `credentials.json`, `client_secret*.json`, `*.db`, raw
data and model checkpoints are git-ignored. Only use synthetic e-mails in
fixtures.
