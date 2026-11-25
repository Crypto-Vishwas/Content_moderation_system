"""TF-IDF + Logistic Regression baseline, evaluated on the same splits as DistilBERT.

    python -m ml.baseline              # train on train split, evaluate on test
    python -m ml.baseline --compare    # also print a side-by-side table with DistilBERT results

Writes ``ml/results/baseline_metrics.json`` and saves the fitted pipeline to
``ml/results/baseline_tfidf_lr.joblib`` (git-ignored).
"""

import argparse
import json

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from ml import config
from ml.dataset import load_split
from ml.metrics import classification_metrics, measure_latency, threshold_sweep
from ml.preprocess import clean_text


def build_pipeline(seed: int = config.SEED) -> Pipeline:
    features = FeatureUnion([
        ("word", TfidfVectorizer(preprocessor=clean_text, lowercase=True, ngram_range=(1, 2),
                                 min_df=2, max_features=200_000, sublinear_tf=True)),
        ("char", TfidfVectorizer(preprocessor=clean_text, lowercase=True, analyzer="char_wb",
                                 ngram_range=(2, 5), min_df=3, max_features=200_000, sublinear_tf=True)),
    ])
    clf = LogisticRegression(C=4.0, max_iter=1000, class_weight="balanced", solver="liblinear", random_state=seed)
    return Pipeline([("tfidf", features), ("clf", clf)])


def compare_table(baseline: dict, distilbert: dict) -> str:
    keys = ["accuracy", "precision", "recall", "f1", "roc_auc", "false_positive_rate"]
    lines = [f"{'metric':<22}{'TF-IDF+LR':>12}{'DistilBERT':>12}"]
    for k in keys:
        b, d = baseline["test"].get(k), distilbert["test"].get(k)
        lines.append(f"{k:<22}{(b if b is not None else float('nan')):>12.4f}{(d if d is not None else float('nan')):>12.4f}")
    bl, dl = baseline.get("latency_single_message", {}), distilbert.get("latency_single_message", {})
    if bl and dl:
        lines.append(f"{'latency p50 (ms)':<22}{bl['p50_ms']:>12.2f}{dl['p50_ms']:>12.2f}")
        lines.append(f"{'latency p95 (ms)':<22}{bl['p95_ms']:>12.2f}{dl['p95_ms']:>12.2f}")
    return "\n".join(lines)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="TF-IDF + Logistic Regression baseline.")
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--compare", action="store_true")
    parser.add_argument("--latency-samples", type=int, default=200)
    args = parser.parse_args(argv)

    train, val, test = load_split("train"), load_split("val"), load_split("test")
    pipe = build_pipeline()
    pipe.fit(train[config.TEXT_COLUMN], train[config.TARGET_COLUMN])

    test_scores = pipe.predict_proba(test[config.TEXT_COLUMN])[:, 1]
    val_scores = pipe.predict_proba(val[config.TEXT_COLUMN])[:, 1]
    results = {
        "model": "tfidf_logreg",
        "test": classification_metrics(test[config.TARGET_COLUMN], test_scores, args.threshold),
        "val_threshold_sweep": threshold_sweep(val[config.TARGET_COLUMN], val_scores),
    }
    latency_texts = test[config.TEXT_COLUMN].sample(
        n=min(args.latency_samples, len(test)), random_state=config.SEED
    ).tolist()
    results["latency_single_message"] = measure_latency(lambda t: pipe.predict_proba([t]), latency_texts)

    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (config.RESULTS_DIR / "baseline_metrics.json").write_text(json.dumps(results, indent=2))
    joblib.dump(pipe, config.RESULTS_DIR / "baseline_tfidf_lr.joblib")
    print(json.dumps(results["test"], indent=2))

    if args.compare:
        path = config.RESULTS_DIR / "distilbert_metrics.json"
        if path.exists():
            table = compare_table(results, json.loads(path.read_text()))
            (config.RESULTS_DIR / "comparison.txt").write_text(table + "\n")
            print("\n" + table)
        else:
            print(f"\n{path} not found — run `python -m ml.evaluate` first to compare.")


if __name__ == "__main__":
    main()
