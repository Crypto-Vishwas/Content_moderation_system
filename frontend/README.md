# Frontend — React + Vite (Member 3)

Dashboard, Gmail connection, contact customization, message list with
warnings, and a protected moderator review page.

## Run

```bash
cd frontend
npm install
cp .env.example .env      # VITE_USE_MOCK=true by default
npm run dev               # http://localhost:5173
npm test                  # component + flow tests
npm run build             # production build in dist/
```

**Mock mode** (`VITE_USE_MOCK=true`): all data comes from
`src/services/mockApi.js`, which applies the same rules as the backend
(exemptions, thresholds 0.30/0.50/0.80, review queue, logs). A "mock" tag and
a user/moderator role switch appear in the navbar.

**Real backend**: set `VITE_USE_MOCK=false` and `VITE_API_BASE_URL`.
Requests send cookies (`credentials: "include"`), so the backend must enable
CORS for `http://localhost:5173` with `allow_credentials=True`.

## Screens

| Route | Page | Features |
|---|---|---|
| `/` | Dashboard | counts (processed/safe/warned/flagged/restricted/exempt), Sync Gmail, analyze text, recent messages |
| `/messages` | Messages | sender, subject, severity + score, status, time; filters; warning modal |
| `/customization` | Contacts | add / remove / enable / disable detection per sender |
| `/gmail` | Gmail connection | connected state, connect/disconnect, OAuth error messages (`?error=`) |
| `/moderator` | Moderator review | moderators only: queue with approve/reject + note, decision history, audit log |

Content of `pending_review`, `restricted`, `rejected` and `user_hidden`
messages is never shown to the user. `warned` messages open the warning
modal (Allow/View → `user_allowed`, Hide/Cancel → `user_hidden`).

## API used (`src/services/api.js`)

From the development plan:

| Method | Endpoint | Body / response |
|---|---|---|
| GET | `/auth/google` | browser redirect to start OAuth |
| GET | `/messages?status=&severity=` | `MessageOut[]` |
| POST | `/messages/sync` | `{processed, skipped_duplicates, errors}` |
| POST | `/moderate` | `{text, sender?}` → `{toxicity_score, severity, action, model_version, exempted}` |
| GET / PUT | `/preferences` | `PreferenceOut[]` / body `{preferences: [{sender_email, display_name, detection_enabled}]}` |
| GET | `/review/queue` | `ReviewItemOut[]` (with nested `message`) |
| POST | `/review/{id}/decision` | `{decision: "approved"|"rejected", note?}` |
| GET | `/moderation/logs?event=` | `ModerationLogOut[]` |

**Additional endpoints the UI needs (please add to the backend):**

| Method | Endpoint | Response | Database function |
|---|---|---|---|
| GET | `/auth/status` | `{connected, email, role, display_name}` | `crud.get_user` |
| POST | `/auth/disconnect` | `{connected: false}` | `crud.set_gmail_connected` |
| GET | `/messages/stats` | `DashboardCounts` | `crud.dashboard_counts` |
| POST | `/messages/{id}/warning-decision` | `{allow: bool}` → `MessageOut` | `crud.apply_warning_decision` |
| GET | `/review/history` | `ReviewItemOut[]` | `crud.list_review_history` |

JSON shapes are the Pydantic models in `backend/database/schemas.py`. Errors
are read from `{"detail": "..."}` (FastAPI default); 401 and 403 get friendly
messages.

## Files

```
src/
  App.jsx, main.jsx, styles.css
  components/  Navbar, MessageCard, ToxicityBadge, WarningModal, MessageList, StateViews
  pages/       Dashboard, GmailConnect, Customization, Messages, ModeratorDashboard
  services/    api.js, mockApi.js, mockData.json, constants.js, useAsync.js
  __tests__/   app.test.jsx
```
