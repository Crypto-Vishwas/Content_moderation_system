// Mirrors backend/database/constants.py — keep in sync.

export const THRESHOLDS = { low: 0.3, medium: 0.5, high: 0.8 };

export function severityForScore(score) {
  if (score === null || score === undefined) return "bypassed";
  if (score >= THRESHOLDS.high) return "high";
  if (score >= THRESHOLDS.medium) return "medium";
  if (score >= THRESHOLDS.low) return "low";
  return "safe";
}

export const SEVERITY_ACTION = {
  safe: "allow",
  low: "warn",
  medium: "review",
  high: "restrict",
  bypassed: "allow",
};

export const ACTION_STATUS = {
  allow: "allowed",
  warn: "warned",
  review: "pending_review",
  restrict: "restricted",
};

export const SEVERITY_LABEL = {
  safe: "Safe",
  low: "Low",
  medium: "Medium",
  high: "High",
  bypassed: "Exempt",
};

export const STATUS_LABEL = {
  allowed: "Allowed",
  warned: "Warning",
  user_allowed: "Viewed by you",
  user_hidden: "Hidden by you",
  pending_review: "Pending review",
  approved: "Approved by moderator",
  rejected: "Rejected by moderator",
  restricted: "Restricted",
};

// Statuses whose content must not be shown.
export const HIDDEN_STATUSES = new Set(["pending_review", "rejected", "restricted", "user_hidden"]);

export const LOG_EVENT_LABEL = {
  classified: "Classified",
  bypassed: "Bypassed (exempt sender)",
  user_allowed: "User viewed warning",
  user_hidden: "User hid warning",
  review_approved: "Moderator approved",
  review_rejected: "Moderator rejected",
  processing_error: "Processing error",
};
