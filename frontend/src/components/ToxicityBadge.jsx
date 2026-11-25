import { SEVERITY_LABEL } from "../services/constants";

/** Severity pill with the score (when the message was analyzed). */
export default function ToxicityBadge({ severity, score }) {
  const label = SEVERITY_LABEL[severity] ?? severity;
  const hasScore = score !== null && score !== undefined;
  return (
    <span
      className={`badge badge-${severity}`}
      title={hasScore ? `Toxicity score ${score.toFixed(2)}` : "Sender is exempt — not analyzed"}
    >
      {label}
      {hasScore && <span className="badge-score">{score.toFixed(2)}</span>}
    </span>
  );
}
