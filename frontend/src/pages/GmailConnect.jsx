import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import api, { USE_MOCK } from "../services/api";
import { ErrorState, Loading } from "../components/StateViews";

// Errors the OAuth callback can redirect back with (?error=...).
const OAUTH_ERRORS = {
  access_denied: "You declined access. Click Connect again and allow Gmail read access to continue.",
  invalid_scope: "The requested Gmail permission is not allowed for this app. Ask the team to check the OAuth scopes.",
  token_refresh_failed: "Your Gmail session expired and could not be refreshed. Please connect again.",
  not_test_user: "This Google account is not on the app's test-user list. Use the team's test account.",
};

export default function GmailConnect({ auth, authLoading, authError, reloadAuth }) {
  const [params] = useSearchParams();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const oauthError = params.get("error");

  async function connect() {
    if (USE_MOCK) {
      setBusy(true);
      await api.mockConnect();
      await reloadAuth();
      setBusy(false);
      return;
    }
    window.location.href = api.connectGmailUrl();
  }

  async function run(action) {
    setBusy(true);
    setError(null);
    try {
      await action();
      await reloadAuth();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  // Backend started with DEV_LOGIN=true: allow signing in without Google (local demos only).
  const showDemoLogin = !USE_MOCK && auth?.dev_login && !auth?.signed_in;
  const showSignOut = !USE_MOCK && auth?.signed_in;

  async function disconnect() {
    setBusy(true);
    setError(null);
    try {
      await api.disconnectGmail();
      await reloadAuth();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  if (authLoading && !auth) return <div className="page"><Loading label="Checking Gmail connection…" /></div>;

  return (
    <div className="page narrow">
      <h1>Gmail connection</h1>
      {authError && <ErrorState error={authError} onRetry={reloadAuth} />}
      {oauthError && (
        <div className="banner banner-error" role="alert">
          {OAUTH_ERRORS[oauthError] || `Google sign-in failed: ${oauthError}`}
        </div>
      )}
      {error && <div className="banner banner-error" role="alert">{error}</div>}

      <section className="card connect-card">
        <div className="connect-status">
          <span className={`dot big ${auth?.connected ? "dot-on" : "dot-off"}`} aria-hidden="true" />
          <div>
            <strong>{auth?.connected ? "Connected" : "Not connected"}</strong>
            <div className="muted">
              {auth?.connected ? `Authorized as ${auth.email}` : "Authorize read access so new mail can be moderated."}
            </div>
          </div>
        </div>
        {auth?.connected ? (
          <button className="btn btn-secondary" onClick={disconnect} disabled={busy}>
            {busy ? "Disconnecting…" : "Disconnect"}
          </button>
        ) : (
          <button className="btn btn-primary" onClick={connect} disabled={busy}>
            {busy ? "Connecting…" : "Connect Gmail"}
          </button>
        )}
      </section>

      {showDemoLogin && (
        <section className="card">
          <h2>Demo sign-in</h2>
          <p className="muted">
            The backend is running with <code>DEV_LOGIN=true</code>, so you can try the app without a Google account.
          </p>
          <div className="button-row">
            <button className="btn btn-primary" onClick={() => run(() => api.devLogin("user"))} disabled={busy}>
              Demo login as user
            </button>
            <button className="btn btn-secondary" onClick={() => run(() => api.devLogin("moderator"))} disabled={busy}>
              Demo login as moderator
            </button>
          </div>
        </section>
      )}

      {showSignOut && (
        <div className="button-row">
          <span className="muted">Signed in as {auth.email} ({auth.role})</span>
          <button className="btn btn-secondary" onClick={() => run(api.logout)} disabled={busy}>
            Sign out
          </button>
        </div>
      )}

      <section className="card">
        <h2>What this app can do</h2>
        <ul className="plain-list">
          <li>Read new messages in your inbox to check them for toxicity.</li>
          <li>Mail reaches Gmail first; it is analyzed after it arrives.</li>
          <li>Only a short preview is stored — never the full e-mail.</li>
          <li>You can exempt trusted contacts on the Contacts page.</li>
        </ul>
      </section>
    </div>
  );
}
