/**
 * API client for the FastAPI backend.
 *
 * VITE_USE_MOCK=true (default) serves everything from mockApi.js so every
 * screen works before the backend exists. Set VITE_USE_MOCK=false and
 * VITE_API_BASE_URL to talk to the real server. Both implementations expose
 * the same functions and return the same JSON shapes
 * (backend/database/schemas.py).
 */
import { mockApi } from "./mockApi";

const BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
export const USE_MOCK = (import.meta.env.VITE_USE_MOCK ?? "true") !== "false";

export class ApiError extends Error {
  constructor(message, status, detail) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

async function request(path, { method = "GET", body, query } = {}) {
  const url = new URL(BASE_URL + path);
  Object.entries(query || {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
  });
  let res;
  try {
    res = await fetch(url, {
      method,
      credentials: "include", // session cookie set by the OAuth callback
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(`Cannot reach the server at ${BASE_URL}. Is the backend running?`, 0);
  }
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const detail = data?.detail ?? data?.error ?? data;
    const msg =
      res.status === 401
        ? "You are not signed in. Connect your Gmail account first."
        : res.status === 403
          ? "You do not have permission to do this."
          : typeof detail === "string"
            ? detail
            : `Request failed (${res.status})`;
    throw new ApiError(msg, res.status, detail);
  }
  return data;
}

const httpApi = {
  // Auth / Gmail connection
  getAuthStatus: () => request("/auth/status"),
  connectGmailUrl: () => `${BASE_URL}/auth/google`,
  disconnectGmail: () => request("/auth/disconnect", { method: "POST" }),
  logout: () => request("/auth/logout", { method: "POST" }),
  // Only works when the backend runs with DEV_LOGIN=true (local demos without Google).
  devLogin: (role = "user") =>
    request("/auth/dev-login", {
      method: "POST",
      body: { email: role === "moderator" ? "demo.moderator@example.com" : "demo.user@example.com", role },
    }),

  // Messages
  getMessages: (filters = {}) => request("/messages", { query: filters }),
  getStats: () => request("/messages/stats"),
  syncMessages: () => request("/messages/sync", { method: "POST" }),
  warningDecision: (id, allow) => request(`/messages/${id}/warning-decision`, { method: "POST", body: { allow } }),

  // Manual analysis
  moderateText: (text, sender) => request("/moderate", { method: "POST", body: { text, sender } }),

  // Preferences (contact exemptions)
  getPreferences: () => request("/preferences"),
  putPreferences: (preferences) => request("/preferences", { method: "PUT", body: { preferences } }),

  // Moderator review
  getReviewQueue: () => request("/review/queue"),
  getReviewHistory: () => request("/review/history"),
  decideReview: (id, decision, note) => request(`/review/${id}/decision`, { method: "POST", body: { decision, note } }),

  // Audit log
  getLogs: (filters = {}) => request("/moderation/logs", { query: filters }),
};

export const api = USE_MOCK ? mockApi : httpApi;
export default api;
