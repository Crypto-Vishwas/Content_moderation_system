/**
 * In-memory mock of the backend. Same function names and JSON shapes as the
 * real API, and the same moderation rules (exemptions, thresholds, review
 * queue, logs), so the UI can be built and demoed without a server.
 */
import seed from "./mockData.json";
import { ACTION_STATUS, SEVERITY_ACTION, severityForScore } from "./constants";

const MOCK_LATENCY_MS = 250;
const MODEL_VERSION = "mock-model";

function parseSender(raw) {
  const m = /^\s*"?([^"<]*?)"?\s*<([^>]+)>\s*$/.exec(raw);
  return m ? { name: m[1] || null, email: m[2].toLowerCase() } : { name: null, email: raw.trim().toLowerCase() };
}

function mockScore(text) {
  const words = ["idiot", "stupid", "dumb", "garbage", "shut up", "hate", "kill", "abusive", "loser"];
  const hits = words.filter((w) => text.toLowerCase().includes(w)).length;
  return Math.min(0.97, 0.04 + hits * 0.32);
}

export function createMockApi({ latency = MOCK_LATENCY_MS } = {}) {
  let nextId = 1;
  const state = {
    user: { ...seed.user, created_at: new Date().toISOString() },
    preferences: seed.preferences.map((p) => ({ ...p, created_at: new Date().toISOString(), updated_at: new Date().toISOString() })),
    messages: [],
    reviews: [],
    logs: [],
    pendingSync: [...seed.sync_batch],
  };

  const wait = (v) => new Promise((r) => setTimeout(() => r(structuredClone(v)), latency));
  const fail = (msg, status = 400) =>
    new Promise((_, rej) => setTimeout(() => rej(Object.assign(new Error(msg), { status })), latency));

  const isExempt = (email) => state.preferences.some((p) => p.sender_email === email && !p.detection_enabled);

  function log(event, msg, extra = {}) {
    state.logs.unshift({
      id: state.logs.length + 1,
      message_id: msg?.id ?? null,
      gmail_message_id: msg?.gmail_message_id ?? null,
      event,
      toxicity_score: msg?.toxicity_score ?? null,
      model_version: msg?.model_version ?? null,
      severity: msg?.severity ?? null,
      action: msg?.action ?? null,
      actor_id: extra.actor_id ?? null,
      details: extra.details ?? null,
      created_at: new Date().toISOString(),
    });
  }

  function ingest(raw, receivedAt = new Date()) {
    if (state.messages.some((m) => m.gmail_message_id === raw.gmail_message_id)) return false;
    const { name, email } = parseSender(raw.sender);
    const exempted = isExempt(email);
    const score = exempted ? null : raw.score;
    const severity = severityForScore(score);
    const action = SEVERITY_ACTION[severity];
    const msg = {
      id: nextId++,
      gmail_message_id: raw.gmail_message_id,
      sender_email: email,
      sender_name: name,
      subject: raw.subject ?? null,
      snippet: (raw.body || "").slice(0, 200) || null,
      received_at: receivedAt.toISOString(),
      processed_at: receivedAt.toISOString(),
      exempted,
      toxicity_score: score,
      model_version: exempted ? null : MODEL_VERSION,
      severity,
      action,
      status: ACTION_STATUS[action],
    };
    state.messages.unshift(msg);
    if (action === "review") {
      state.reviews.push({ id: state.reviews.length + 1, message_id: msg.id, status: "pending", reviewer_id: null, decision_note: null, created_at: msg.processed_at, decided_at: null });
    }
    log(exempted ? "bypassed" : "classified", msg);
    return true;
  }

  [...seed.messages].reverse().forEach((m) => ingest(m, new Date(Date.now() - m.minutes_ago * 60000)));

  const withMessage = (r) => ({ ...r, message: state.messages.find((m) => m.id === r.message_id) });

  return {
    async getAuthStatus() {
      const u = state.user;
      return wait({ connected: u.gmail_connected, email: u.gmail_connected ? u.email : null, role: u.role, display_name: u.display_name });
    },
    connectGmailUrl: () => "#mock-oauth",
    async mockConnect() {
      state.user.gmail_connected = true;
      return wait({ connected: true });
    },
    async disconnectGmail() {
      state.user.gmail_connected = false;
      return wait({ connected: false });
    },
    async setMockRole(role) {
      state.user.role = role;
      return wait({ role });
    },

    async getMessages({ status, severity } = {}) {
      return wait(state.messages.filter((m) => (!status || m.status === status) && (!severity || m.severity === severity)));
    },
    async getStats() {
      const c = { processed: 0, safe: 0, warned: 0, flagged: 0, restricted: 0, exempted: 0 };
      const key = { safe: "safe", low: "warned", medium: "flagged", high: "restricted", bypassed: "exempted" };
      state.messages.forEach((m) => { c.processed++; c[key[m.severity]]++; });
      return wait(c);
    },
    async syncMessages() {
      if (!state.user.gmail_connected) return fail("Gmail is not connected. Connect your account first.", 401);
      let processed = 0;
      state.pendingSync.splice(0).forEach((m) => { if (ingest(m)) processed++; });
      return wait({ processed, skipped_duplicates: 0, errors: 0 });
    },
    async warningDecision(id, allow) {
      const m = state.messages.find((x) => x.id === id);
      if (!m) return fail("Message not found", 404);
      if (!["warned", "user_allowed", "user_hidden"].includes(m.status)) return fail(`Message is '${m.status}', not a warning`, 409);
      m.status = allow ? "user_allowed" : "user_hidden";
      log(allow ? "user_allowed" : "user_hidden", m, { actor_id: state.user.id });
      return wait(m);
    },

    async moderateText(text, sender) {
      if (!text || !text.trim()) return fail("Text is required", 422);
      if (sender && isExempt(parseSender(sender).email)) {
        return wait({ toxicity_score: null, severity: "bypassed", action: "allow", model_version: null, exempted: true });
      }
      const score = Math.round(mockScore(text) * 10000) / 10000;
      const severity = severityForScore(score);
      return wait({ toxicity_score: score, severity, action: SEVERITY_ACTION[severity], model_version: MODEL_VERSION, exempted: false });
    },

    async getPreferences() {
      return wait([...state.preferences].sort((a, b) => a.sender_email.localeCompare(b.sender_email)));
    },
    async putPreferences(prefs) {
      const bad = prefs.find((p) => !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test((p.sender_email || "").trim()));
      if (bad) return fail(`Invalid e-mail address: ${bad.sender_email}`, 422);
      const now = new Date().toISOString();
      const byEmail = new Map();
      prefs.forEach((p) => byEmail.set(p.sender_email.trim().toLowerCase(), p));
      state.preferences = [...byEmail.entries()].map(([email, p], i) => {
        const old = state.preferences.find((o) => o.sender_email === email);
        return {
          id: old?.id ?? 1000 + i,
          sender_email: email,
          display_name: p.display_name || null,
          detection_enabled: p.detection_enabled !== false,
          created_at: old?.created_at ?? now,
          updated_at: now,
        };
      });
      return wait([...state.preferences].sort((a, b) => a.sender_email.localeCompare(b.sender_email)));
    },

    async getReviewQueue() {
      if (state.user.role !== "moderator") return fail("Moderators only", 403);
      return wait(state.reviews.filter((r) => r.status === "pending").map(withMessage));
    },
    async getReviewHistory() {
      if (state.user.role !== "moderator") return fail("Moderators only", 403);
      return wait(state.reviews.filter((r) => r.status !== "pending").sort((a, b) => b.decided_at.localeCompare(a.decided_at)).map(withMessage));
    },
    async decideReview(id, decision, note) {
      if (state.user.role !== "moderator") return fail("Moderators only", 403);
      const r = state.reviews.find((x) => x.id === id);
      if (!r) return fail("Review not found", 404);
      if (r.status !== "pending") return fail(`Review already ${r.status}`, 409);
      r.status = decision;
      r.reviewer_id = state.user.id;
      r.decision_note = note || null;
      r.decided_at = new Date().toISOString();
      const m = state.messages.find((x) => x.id === r.message_id);
      m.status = decision === "approved" ? "approved" : "rejected";
      log(decision === "approved" ? "review_approved" : "review_rejected", m, { actor_id: state.user.id, details: note });
      return wait(withMessage(r));
    },

    async getLogs({ event } = {}) {
      return wait(state.logs.filter((l) => !event || l.event === event));
    },
  };
}

export const mockApi = createMockApi();
