# Content Moderation System for Gmail

Reads new e-mails from a connected Gmail inbox, scores each one with a fine-tuned
**DistilBERT** toxicity classifier, and decides what the user sees: safe mail is shown,
mildly toxic mail is shown behind a warning, more toxic mail goes to a human moderator,
and highly toxic mail is hidden. Trusted contacts can be exempted from checking.

| Part | Stack | Docs |
|---|---|---|
| ML model | PyTorch, Hugging Face Transformers, scikit-learn | [ml/README.md](ml/README.md) |
| Backend | FastAPI, Google OAuth + Gmail API | [docs/backend.md](docs/backend.md) |
| Database & tests | SQLite, SQLAlchemy, pytest | [docs/database.md](docs/database.md) |
| Frontend | React 19, Vite, React Router | [frontend/README.md](frontend/README.md) |

## How it works

```
Gmail inbox ──(OAuth, read-only)──▶ FastAPI backend ──▶ exempt sender? ──yes──▶ allowed (model not run)
                                         │                     │ no
                                         │                     ▼
                                         │            DistilBERT score 0–1
                                         │                     │
                                         ▼                     ▼
                                   SQLite database ◀── severity + action + audit log
                                         │
                                         ▼
                                  React dashboard (user view + moderator review queue)
```

| Score | Severity | Action | What the user sees |
|---|---|---|---|
| < 0.30 | safe | allow | message shown normally |
| 0.30 – 0.50 | low | warn | warning first; the user chooses *Allow / View* or *Hide / Cancel* |
| 0.50 – 0.80 | medium | review | hidden until a moderator approves or rejects it |
| ≥ 0.80 | high | restrict | hidden automatically |
| exempt sender | bypassed | allow | shown; the model is not run |

The thresholds come from the validation threshold sweep and can be changed in `.env`
(`THRESHOLD_LOW`, `THRESHOLD_MEDIUM`, `THRESHOLD_HIGH`). Only a short snippet of each e-mail
is stored, never the full body.

## Screenshots

Shown with the frontend's built-in demo data (`VITE_USE_MOCK=true`).

| Dashboard | Messages |
|---|---|
| ![Dashboard with message counts and the analyze-text box](docs/screenshots/dashboard.png) | ![Message list with severity badges, a warning, a held message and a hidden message](docs/screenshots/messages.png) |

![Moderator review queue with approve and reject buttons](docs/screenshots/moderator.png)

## Results

DistilBERT fine-tuned on the Jigsaw Toxic Comment dataset (159k comments, 80/10/10 stratified
split after de-duplication). Test set of 15,936 comments, threshold 0.5:

| Metric | TF-IDF + LogReg baseline | **DistilBERT** |
|---|---|---|
| Accuracy | 0.958 | **0.968** |
| Precision | 0.777 | **0.864** |
| Recall | **0.826** | 0.817 |
| F1 | 0.801 | **0.840** |
| ROC-AUC | 0.978 | **0.987** |
| False positive rate | 2.68% | **1.46%** |
| Latency p50 (CPU, one message) | 0.7 ms | 15.4 ms |

DistilBERT flags about 45% fewer clean messages than the baseline at almost the same recall.
Training details, the threshold sweep and limitations are in [ml/README.md](ml/README.md).

## Quick start

Requirements: Python 3.9+, Node.js 20+.

```bash
git clone https://github.com/Crypto-Vishwas/Content_moderation_system.git
cd Content_moderation_system
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 1. Demo, no Google account or model needed

```bash
./scripts/run_dev.sh --demo
```

This starts the backend on http://localhost:8000 and the frontend on http://localhost:5173 using a
demo inbox and a keyword scorer instead of the model. Open the **Gmail** page and click
**Demo login as user** or **Demo login as moderator**, then **Sync** on the Dashboard.

To try only the UI with no backend at all: `cd frontend && npm install && npm run dev`
(the frontend uses built-in mock data by default).

### 2. With the real DistilBERT model

The trained model (~250 MB) is too large for Git. Either:

- **Download it:** get [`saved_model.zip` from Google Drive](https://drive.google.com/file/d/1A0HJRvr0ywCvelhAJIgd3AI_HXZG5nrQ/view?usp=drive_link)
  and unzip it so that `ml/saved_model/config.json` exists (`unzip saved_model.zip -d ml/`), or
- **Train it yourself:** follow [ml/README.md](ml/README.md) (about 6 hours on an Apple M4, faster on a GPU).

Then:

```bash
pip install -r ml/requirements.txt
cp .env.example .env                    # set MODEL_MODE=real, GMAIL_MODE=mock, DEV_LOGIN=true
cp frontend/.env.example frontend/.env  # set VITE_USE_MOCK=false
./scripts/run_dev.sh
```

### 3. With a real Gmail account

Create Google OAuth credentials as described in
[docs/backend.md](docs/backend.md#google-cloud-setup-for-gmail_modegoogle), then in `.env` set
`GMAIL_MODE=google`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, a random `SESSION_SECRET`,
`MODERATOR_EMAILS`, and `DEV_LOGIN=false`. Run `./scripts/run_dev.sh` and click **Connect Gmail**.

## Tests

```bash
pytest -q                         # backend, database, Gmail mock, API and ML pipeline tests
cd frontend && npm test           # component and flow tests
```

The backend tests use an in-memory database, a mock Gmail inbox and a fake classifier, so they need
neither Google credentials nor the trained model. The ML pipeline tests are skipped if
`numpy`/`pandas` are not installed. GitHub Actions runs both suites on every push and pull request
([.github/workflows/ci.yml](.github/workflows/ci.yml)).

## Project structure

```
ml/            data audit and splits, training, evaluation, baseline, inference API, results/
backend/       FastAPI app: routes/ (auth, gmail, moderation, review), services/, database/
frontend/      React app: pages/, components/, services/ (API client + mock API)
tests/         pytest suite and fixtures (sample_messages.json is the demo inbox)
docs/          backend and database documentation
scripts/       run_dev.sh: start backend and frontend together
```

## Limitations

- The model was trained on Wikipedia talk-page comments, not e-mail, and is English only.
- The score is binary (toxic or not) and does not say which kind of toxicity.
- Identity terms can raise scores, a known bias of the Jigsaw data.
- Moderation happens after mail reaches Gmail; the app does not block delivery.
- The Google OAuth app is in Testing mode, so only accounts added as test users can connect.

## Security notes

- Never commit `.env`, OAuth client secrets, tokens or the database (all are git-ignored).
- `DEV_LOGIN=true` lets anyone sign in as any user. Use it only on your own machine.
- Gmail access is read-only (`gmail.readonly`).
