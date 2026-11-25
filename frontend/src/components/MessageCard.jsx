import ToxicityBadge from "./ToxicityBadge";
import { HIDDEN_STATUSES, STATUS_LABEL } from "../services/constants";
import { formatTime } from "../services/useAsync";

const HIDDEN_REASON = {
  pending_review: "Hidden while a moderator reviews this message.",
  rejected: "A moderator rejected this message.",
  restricted: "Hidden automatically: high toxicity.",
  user_hidden: "You chose to hide this message.",
};

export default function MessageCard({ message, onReveal }) {
  const { status } = message;
  const hidden = HIDDEN_STATUSES.has(status);
  const warned = status === "warned";

  return (
    <article className={`card message-card status-${status}`}>
      <header className="message-head">
        <div className="message-from">
          <strong>{message.sender_name || message.sender_email}</strong>
          {message.sender_name && <span className="muted"> &lt;{message.sender_email}&gt;</span>}
        </div>
        <ToxicityBadge severity={message.severity} score={message.toxicity_score} />
      </header>
      <div className="message-subject">{message.subject || <em className="muted">(no subject)</em>}</div>

      {hidden ? (
        <p className="message-body hidden-body">{HIDDEN_REASON[status]}</p>
      ) : warned ? (
        <div className="message-body warned-body">
          <span>This message may be offensive.</span>
          <button className="btn btn-small btn-secondary" onClick={() => onReveal?.(message)}>
            Review warning
          </button>
        </div>
      ) : (
        <p className="message-body">{message.snippet || <em className="muted">(no preview)</em>}</p>
      )}

      <footer className="message-foot muted">
        <span className={`status-pill pill-${status}`}>{STATUS_LABEL[status] ?? status}</span>
        <span title={message.processed_at}>Processed {formatTime(message.processed_at)}</span>
        {message.exempted && <span>Sender exempt — not analyzed</span>}
      </footer>
    </article>
  );
}
