import { useState } from "react";
import api from "../services/api";
import { formatTime, useAsync } from "../services/useAsync";
import { LOG_EVENT_LABEL } from "../services/constants";
import ToxicityBadge from "../components/ToxicityBadge";
import { Empty, ErrorState, Loading } from "../components/StateViews";

function ReviewItem({ item, onDecided }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const m = item.message;

  async function decide(decision) {
    setBusy(true);
    setError(null);
    try {
      await api.decideReview(item.id, decision, note || undefined);
      onDecided();
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  }

  return (
    <article className="card review-item">
      <header className="message-head">
        <div>
          <strong>{m.sender_name || m.sender_email}</strong>
          <div className="muted small">{m.sender_email} · queued {formatTime(item.created_at)}</div>
        </div>
        <ToxicityBadge severity={m.severity} score={m.toxicity_score} />
      </header>
      <div className="message-subject">{m.subject || <em className="muted">(no subject)</em>}</div>
      <blockquote className="review-snippet">{m.snippet || <em className="muted">(no preview stored)</em>}</blockquote>
      <input
        aria-label={`Note for review ${item.id}`}
        placeholder="Note (optional)"
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      {error && <div className="field-error" role="alert">{error}</div>}
      <div className="row">
        <button className="btn btn-danger" disabled={busy} onClick={() => decide("rejected")}>
          Reject (keep hidden)
        </button>
        <button className="btn btn-primary" disabled={busy} onClick={() => decide("approved")}>
          Approve (show to user)
        </button>
      </div>
    </article>
  );
}

function Queue() {
  const queue = useAsync(() => api.getReviewQueue(), []);
  if (queue.loading && !queue.data) return <Loading />;
  if (queue.error) return <ErrorState error={queue.error} onRetry={queue.reload} />;
  if (queue.data.length === 0) return <Empty title="Queue is empty">No messages are waiting for review.</Empty>;
  return (
    <div className="message-list">
      {queue.data.map((item) => (
        <ReviewItem key={item.id} item={item} onDecided={queue.reload} />
      ))}
    </div>
  );
}

function History() {
  const hist = useAsync(() => api.getReviewHistory(), []);
  if (hist.loading && !hist.data) return <Loading />;
  if (hist.error) return <ErrorState error={hist.error} onRetry={hist.reload} />;
  if (hist.data.length === 0) return <Empty title="No decisions yet" />;
  return (
    <table className="table">
      <thead>
        <tr><th>Decided</th><th>Sender</th><th>Subject</th><th>Score</th><th>Decision</th><th>Note</th></tr>
      </thead>
      <tbody>
        {hist.data.map((r) => (
          <tr key={r.id}>
            <td title={r.decided_at}>{formatTime(r.decided_at)}</td>
            <td>{r.message.sender_email}</td>
            <td>{r.message.subject || "—"}</td>
            <td>{r.message.toxicity_score?.toFixed(2) ?? "—"}</td>
            <td><span className={`status-pill pill-${r.status}`}>{r.status}</span></td>
            <td>{r.decision_note || "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Logs() {
  const [event, setEvent] = useState("");
  const logs = useAsync(() => api.getLogs({ event }), [event]);
  return (
    <>
      <select aria-label="Filter log events" value={event} onChange={(e) => setEvent(e.target.value)}>
        <option value="">All events</option>
        {Object.entries(LOG_EVENT_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      {logs.loading && !logs.data ? (
        <Loading />
      ) : logs.error ? (
        <ErrorState error={logs.error} onRetry={logs.reload} />
      ) : logs.data.length === 0 ? (
        <Empty title="No log entries" />
      ) : (
        <table className="table">
          <thead>
            <tr><th>Time</th><th>Event</th><th>Message</th><th>Score</th><th>Severity</th><th>Model</th><th>Details</th></tr>
          </thead>
          <tbody>
            {logs.data.map((l) => (
              <tr key={l.id}>
                <td title={l.created_at}>{formatTime(l.created_at)}</td>
                <td>{LOG_EVENT_LABEL[l.event] ?? l.event}</td>
                <td className="mono">{l.gmail_message_id || "—"}</td>
                <td>{l.toxicity_score?.toFixed(2) ?? "—"}</td>
                <td>{l.severity || "—"}</td>
                <td>{l.model_version || "—"}</td>
                <td>{l.details || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

const TABS = { queue: "Review queue", history: "Decision history", logs: "Audit log" };

export default function ModeratorDashboard({ auth }) {
  const [tab, setTab] = useState("queue");

  if (!auth) return <div className="page"><Loading label="Checking access…" /></div>;
  if (auth.role !== "moderator") {
    return (
      <div className="page narrow">
        <h1>Moderator review</h1>
        <div className="state state-error" role="alert">
          <strong>Moderators only.</strong>
          <span>Your account does not have moderator access.</span>
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      <h1>Moderator review</h1>
      <div className="tabs" role="tablist">
        {Object.entries(TABS).map(([k, v]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "active" : ""} onClick={() => setTab(k)}>
            {v}
          </button>
        ))}
      </div>
      <div role="tabpanel">
        {tab === "queue" && <Queue />}
        {tab === "history" && <History />}
        {tab === "logs" && <Logs />}
      </div>
    </div>
  );
}
