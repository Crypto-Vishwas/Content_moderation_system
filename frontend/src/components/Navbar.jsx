import { useState } from "react";
import { NavLink } from "react-router-dom";
import { USE_MOCK } from "../services/api";

const LINKS = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/messages", label: "Messages" },
  { to: "/customization", label: "Contacts" },
  { to: "/gmail", label: "Gmail" },
  { to: "/moderator", label: "Moderator", moderatorOnly: true },
];

export default function Navbar({ auth, onMockRole }) {
  const [open, setOpen] = useState(false);
  const isModerator = auth?.role === "moderator";

  return (
    <nav className="navbar">
      <div className="nav-brand">
        <svg viewBox="0 0 32 32" width="22" height="22" aria-hidden="true">
          <path d="M16 3 5 7v8c0 7 4.7 12 11 14 6.3-2 11-7 11-14V7z" fill="currentColor" />
        </svg>
        <span>Content Moderation</span>
        {USE_MOCK && <span className="mock-tag" title="Using built-in mock data">mock</span>}
      </div>
      <button className="nav-toggle" aria-expanded={open} aria-label="Menu" onClick={() => setOpen(!open)}>
        ☰
      </button>
      <ul className={`nav-links ${open ? "open" : ""}`} onClick={() => setOpen(false)}>
        {LINKS.filter((l) => !l.moderatorOnly || isModerator).map((l) => (
          <li key={l.to}>
            <NavLink to={l.to} end={l.end}>
              {l.label}
            </NavLink>
          </li>
        ))}
      </ul>
      <div className="nav-user">
        <span className={`dot ${auth?.connected ? "dot-on" : "dot-off"}`} aria-hidden="true" />
        <span className="muted">{auth?.connected ? auth.email : "Gmail not connected"}</span>
        {USE_MOCK && onMockRole && (
          <select
            aria-label="Mock role"
            value={auth?.role || "user"}
            onChange={(e) => onMockRole(e.target.value)}
          >
            <option value="user">user</option>
            <option value="moderator">moderator</option>
          </select>
        )}
      </div>
    </nav>
  );
}
