import { useState } from "react";
import { Link } from "react-router-dom";
import api from "../services/api";
import { useAsync } from "../services/useAsync";
import { SEVERITY_LABEL } from "../services/constants";
import MessageList from "../components/MessageList";
import ToxicityBadge from "../components/ToxicityBadge";
import { Empty, ErrorState, Loading } from "../components/StateViews";

const CARDS = [
  { key: "processed", label: "Processed" },
  { key: "safe", label: "Safe" },
  { key: "warned", label: "Warned" },
  { key: "flagged", label: "Flagged for review" },
  { key: "restricted", label: "Restricted" },
  { key: "exempted", label: "Exempt senders" },
];

function AnalyzeBox() {
  const [text, setText] = useState("");
  const [sender, setSender] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await api.moderateText(text, sender || undefined));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card">
      <h2>Analyze text</h2>
      <p className="muted">Check any text with the model without saving it.</p>
      <form onSubmit={submit} className="stack">
        <textarea
          aria-label="Text to analyze"
          rows={3}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Paste a message…"
        />
        <div className="row">
          <input
            aria-label="Sender (optional)"
            value={sender}
            onChange={(e) => setSender(e.target.value)}
            placeholder="Sender e-mail (optional, checks exemptions)"
          />
          <button className="btn btn-primary" disabled={busy || !text.trim()}>
            {busy ? "Analyzing…" : "Analyze"}
          </button>
        </div>
      </form>
      {error && <div className="banner banner-error" role="alert">{error}</div>}
      {result && (
        <div className="analyze-result" role="status">
          <ToxicityBadge severity={result.severity} score={result.toxicity_score} />
          <span>
            {result.exempted
              ? "Sender is exempt — the model was not run."
              : `${SEVERITY_LABEL[result.severity]} → action: ${result.action}`}
          </span>
          {result.model_version && <span className="muted">model {result.model_version}</span>}
        </div>
      )}
    </section>
  );
}

export default function Dashboard({ auth }) {
  const stats = useAsync(() => api.getStats(), []);
  const recent = useAsync(() => api.getMessages(), []);
  const [sync, setSync] = useState({ busy: false, msg: null, error: null });

  async function runSync() {
    setSync({ busy: true, msg: null, error: null });
    try {
      const r = await api.syncMessages();
      setSync({ busy: false, msg: `Synced: ${r.processed} new, ${r.skipped_duplicates} already processed, ${r.errors} errors.`, error: null });
      stats.reload();
      recent.reload();
    } catch (e) {
      setSync({ busy: false, msg: null, error: e.message });
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <h1>Dashboard</h1>
        <button className="btn btn-primary" onClick={runSync} disabled={sync.busy || !auth?.connected}>
          {sync.busy ? "Syncing…" : "Sync Gmail"}
        </button>
      </div>
      {!auth?.connected && (
        <div className="banner banner-info">
          Gmail is not connected. <Link to="/gmail">Connect your account</Link> to process new mail.
        </div>
      )}
      {sync.msg && <div className="banner banner-ok" role="status">{sync.msg}</div>}
      {sync.error && <div className="banner banner-error" role="alert">{sync.error}</div>}

      {stats.loading && !stats.data ? (
        <Loading />
      ) : stats.error ? (
        <ErrorState error={stats.error} onRetry={stats.reload} />
      ) : (
        <div className="stat-grid">
          {CARDS.map((c) => (
            <div key={c.key} className={`stat stat-${c.key}`}>
              <span className="stat-value">{stats.data[c.key]}</span>
              <span className="stat-label">{c.label}</span>
            </div>
          ))}
        </div>
      )}

      <AnalyzeBox />

      <section>
        <div className="page-head">
          <h2>Recent messages</h2>
          <Link to="/messages">View all →</Link>
        </div>
        {recent.loading && !recent.data ? (
          <Loading />
        ) : recent.error ? (
          <ErrorState error={recent.error} onRetry={recent.reload} />
        ) : recent.data.length === 0 ? (
          <Empty title="No messages yet">Sync Gmail to process new mail.</Empty>
        ) : (
          <MessageList
            messages={recent.data.slice(0, 5)}
            onChanged={() => {
              recent.reload();
              stats.reload();
            }}
          />
        )}
      </section>
    </div>
  );
}
