import { useEffect, useRef } from "react";

/**
 * Shown before revealing a "warned" (low severity) message.
 * Allow/View reveals it; Hide/Cancel keeps it hidden. Both are recorded.
 */
export default function WarningModal({ message, busy, onAllow, onHide, onClose }) {
  const allowRef = useRef(null);

  useEffect(() => {
    allowRef.current?.focus();
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  if (!message) return null;
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="warn-title"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 id="warn-title">This message may be offensive</h2>
        <p>
          The message from <strong>{message.sender_name || message.sender_email}</strong>
          {message.subject ? <> with subject “{message.subject}”</> : null} was flagged as possibly
          toxic (score {message.toxicity_score?.toFixed(2)}). Do you want to view it?
        </p>
        <div className="modal-actions">
          <button className="btn btn-secondary" disabled={busy} onClick={onHide}>
            Hide / Cancel
          </button>
          <button ref={allowRef} className="btn btn-primary" disabled={busy} onClick={onAllow}>
            Allow / View
          </button>
        </div>
      </div>
    </div>
  );
}
