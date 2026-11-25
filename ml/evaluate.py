"""Evaluate the saved DistilBERT model on the held-out test split.

Reports accuracy, precision, recall, F1, ROC-AUC, confusion matrix, a threshold
sweep (on validation data, for choosing moderation thresholds), sample false
positives, and single-message inference latency.

    python -m ml.evaluate
    python -m ml.evaluate --latency-samples 200

Writes ``ml/results/distilbert_metrics.json`` and
``ml/results/distilbert_false_positives.csv``.
"""

import argparse
import json

import pandas as pd

from ml import config
from ml.dataset import load_split
from ml.metrics import classification_metrics, measure_latency, threshold_sweep


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate the fine-tuned DistilBERT model.")
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--latency-samples", type=int, default=200)
    parser.add_argument("--max-test-rows", type=int, default=0, help="Limit test rows (quick runs).")
    args = parser.parse_args(argv)

    from ml.inference import get_classifier

    clf = get_classifier()
    test = load_split("test")
    val = load_split("val")
    if args.max_test_rows:
        test = test.head(args.max_test_rows)
        val = val.head(args.max_test_rows)

    test_scores = clf.score_batch(test[config.TEXT_COLUMN].tolist())
    val_scores = clf.score_batch(val[config.TEXT_COLUMN].tolist())

    results = {
        "model": "distilbert",
        "model_version": clf.model_version,
        "test": classification_metrics(test[config.TARGET_COLUMN], test_scores, args.threshold),
        "val_threshold_sweep": threshold_sweep(val[config.TARGET_COLUMN], val_scores),
    }

    latency_texts = test[config.TEXT_COLUMN].sample(
        n=min(args.latency_samples, len(test)), random_state=config.SEED
    ).tolist()
    results["latency_single_message"] = measure_latency(lambda t: clf.score_batch([t]), latency_texts)
    results["latency_single_message"]["device"] = str(clf.device)

    test = test.assign(score=test_scores)
    fp = test[(test["score"] >= args.threshold) & (test[config.TARGET_COLUMN] == 0)]
    fp = fp.sort_values("score", ascending=False)
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    fp[[config.TEXT_COLUMN, "score"]].head(100).to_csv(
        config.RESULTS_DIR / "distilbert_false_positives.csv", index=False
    )
    results["false_positives_total"] = int(len(fp))

    out = config.RESULTS_DIR / "distilbert_metrics.json"
    out.write_text(json.dumps(results, indent=2))
    print(json.dumps({k: v for k, v in results.items() if k != "val_threshold_sweep"}, indent=2))
    print("\nThreshold sweep (validation):")
    print(pd.DataFrame(results["val_threshold_sweep"]).to_string(index=False))
    print(f"\nResults written to {out}")


if __name__ == "__main__":
    main()
