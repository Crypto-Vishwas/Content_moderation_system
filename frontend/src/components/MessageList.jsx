import { useState } from "react";
import api from "../services/api";
import MessageCard from "./MessageCard";
import WarningModal from "./WarningModal";

/** List of MessageCards with the warning (Allow/View, Hide/Cancel) flow wired up. */
export default function MessageList({ messages, onChanged }) {
  const [warning, setWarning] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function decide(allow) {
    setBusy(true);
    setError(null);
    try {
      const updated = await api.warningDecision(warning.id, allow);
      onChanged?.(updated);
      setWarning(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {error && <div className="banner banner-error" role="alert">{error}</div>}
      <div className="message-list">
        {messages.map((m) => (
          <MessageCard key={m.id} message={m} onReveal={setWarning} />
        ))}
      </div>
      {warning && (
        <WarningModal
          message={warning}
          busy={busy}
          onAllow={() => decide(true)}
          onHide={() => decide(false)}
          onClose={() => !busy && setWarning(null)}
        />
      )}
    </>
  );
}
