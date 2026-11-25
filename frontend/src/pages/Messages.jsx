import { useState } from "react";
import api from "../services/api";
import { useAsync } from "../services/useAsync";
import { SEVERITY_LABEL, STATUS_LABEL } from "../services/constants";
import MessageList from "../components/MessageList";
import { Empty, ErrorState, Loading } from "../components/StateViews";

export default function Messages() {
  const [status, setStatus] = useState("");
  const [severity, setSeverity] = useState("");
  const list = useAsync(() => api.getMessages({ status, severity }), [status, severity]);

  return (
    <div className="page">
      <div className="page-head">
        <h1>Messages</h1>
        <div className="row filters">
          <select aria-label="Filter by status" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>
            {Object.entries(STATUS_LABEL).map(([k, v]) => (
              <option key={k} value={k}>{v}</option>
            ))}
          </select>
          <select aria-label="Filter by severity" value={severity} onChange={(e) => setSeverity(e.target.value)}>
            <option value="">All severities</option>
            {Object.entries(SEVERITY_LABEL).map(([k, v]) => (
              <option key={k} value={k}>{v}</option>
            ))}
          </select>
          <button className="btn btn-secondary" onClick={list.reload}>Refresh</button>
        </div>
      </div>

      {list.loading && !list.data ? (
        <Loading />
      ) : list.error ? (
        <ErrorState error={list.error} onRetry={list.reload} />
      ) : list.data.length === 0 ? (
        <Empty title="No messages match">
          {status || severity ? "Try clearing the filters." : "Sync Gmail from the dashboard to process new mail."}
        </Empty>
      ) : (
        <MessageList
          messages={list.data}
          onChanged={(updated) => list.setData((d) => d.map((m) => (m.id === updated.id ? updated : m)))}
        />
      )}
    </div>
  );
}
