"""Unit tests for the ML data pipeline. No GPU, dataset download or trained model needed."""

import pytest

# ML packages live in ml/requirements.txt; skip (not fail) when only the backend deps are installed.
np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")

from ml import config
from ml.dataset import add_binary_target, audit, clean_and_deduplicate, stratified_split
from ml.metrics import classification_metrics, threshold_sweep
from ml.preprocess import clean_text


def _synthetic(n=400, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        toxic = int(rng.random() < 0.15)
        row = {"id": f"id{i}", config.TEXT_COLUMN: f"comment number {i} " + ("you idiot" if toxic else "nice work")}
        for c in config.LABEL_COLUMNS:
            row[c] = 0
        row["toxic"] = toxic
        row["insult"] = int(toxic and rng.random() < 0.5)
        rows.append(row)
    # exact + whitespace/case-variant duplicates with conflicting labels
    rows.append({**rows[0], "id": "dup1"})
    rows.append({**rows[1], "id": "dup2", config.TEXT_COLUMN: "  " + rows[1][config.TEXT_COLUMN] + "  ", "toxic": 1})
    rows.append({"id": "nan", config.TEXT_COLUMN: None, **{c: 0 for c in config.LABEL_COLUMNS}})
    return pd.DataFrame(rows)


def test_clean_text_normalises_email_content():
    raw = "Hi&nbsp;there <b>you</b>\n\n visit https://x.com/a or mail a.b@c.org"
    assert clean_text(raw) == "Hi there you visit [URL] or mail [EMAIL]"
    assert clean_text(None) == ""
    assert clean_text("   \n\t ") == ""


def test_binary_target_is_any_label():
    df = pd.DataFrame([{**{c: 0 for c in config.LABEL_COLUMNS}, "threat": 1},
                       {c: 0 for c in config.LABEL_COLUMNS}])
    assert add_binary_target(df)[config.TARGET_COLUMN].tolist() == [1, 0]


def test_audit_reports_missing_duplicates_and_imbalance():
    report = audit(add_binary_target(_synthetic()))
    assert report["missing_values"][config.TEXT_COLUMN] == 1
    assert report["duplicate_texts_exact"] >= 1
    assert report["duplicate_texts_normalized"] >= 2
    assert 0 < report["binary_target"]["positive_rate"] < 0.5


def test_dedup_removes_missing_and_duplicates_and_keeps_max_label():
    clean = clean_and_deduplicate(_synthetic())
    norm = clean[config.TEXT_COLUMN].map(clean_text)
    assert not norm.duplicated().any()
    assert clean[config.TEXT_COLUMN].notna().all()
    row1 = clean[norm == clean_text("comment number 1 nice work")]
    if len(row1):  # row 1 may have been toxic already
        assert row1["toxic"].iloc[0] == 1


def test_stratified_split_has_no_leakage_and_keeps_ratio():
    clean = clean_and_deduplicate(_synthetic(n=1000))
    train, val, test = stratified_split(clean)
    sets = [set(p[config.TEXT_COLUMN]) for p in (train, val, test)]
    assert not (sets[0] & sets[1]) and not (sets[0] & sets[2]) and not (sets[1] & sets[2])
    assert len(train) + len(val) + len(test) == len(clean)
    overall = clean[config.TARGET_COLUMN].mean()
    for part in (train, val, test):
        assert abs(part[config.TARGET_COLUMN].mean() - overall) < 0.03
        assert set(config.LABEL_COLUMNS) <= set(part.columns)  # original labels retained


def test_metrics_confusion_matrix_and_sweep():
    m = classification_metrics([0, 0, 1, 1], [0.1, 0.6, 0.4, 0.9], threshold=0.5)
    assert m["confusion_matrix"] == {"tn": 1, "fp": 1, "fn": 1, "tp": 1}
    assert m["precision"] == m["recall"] == m["f1"] == 0.5
    assert len(threshold_sweep([0, 1], [0.2, 0.8])) > 5


def test_baseline_pipeline_learns_synthetic_signal():
    from ml.baseline import build_pipeline

    clean = clean_and_deduplicate(_synthetic(n=600))
    train, _, test = stratified_split(clean)
    pipe = build_pipeline().fit(train[config.TEXT_COLUMN], train[config.TARGET_COLUMN])
    scores = pipe.predict_proba(test[config.TEXT_COLUMN])[:, 1]
    assert classification_metrics(test[config.TARGET_COLUMN], scores)["f1"] > 0.9


def test_inference_errors_without_model(tmp_path, monkeypatch):
    import ml.inference as inf

    monkeypatch.setattr(inf, "_classifier", None)
    monkeypatch.setattr(config, "SAVED_MODEL_DIR", tmp_path)
    with pytest.raises(TypeError):
        inf.predict_toxicity(None)
    with pytest.raises(inf.ModelNotAvailableError):
        inf.predict_toxicity("hello")


def test_inference_contract_with_stub_classifier(monkeypatch):
    import ml.inference as inf

    class Stub:
        model_version = "distilbert-test"

        def score_batch(self, texts):
            return [0.123456 if "bad" in t else 0.01 for t in texts]

    monkeypatch.setattr(inf, "_classifier", Stub())
    out = inf.predict_toxicity("this is bad")
    assert out == {"toxicity_score": 0.1235, "model_version": "distilbert-test"}
    assert inf.predict_toxicity("   ")["toxicity_score"] == 0.0
    assert [r["toxicity_score"] for r in inf.predict_toxicity_batch(["ok", "bad"])] == [0.01, 0.1235]
    assert 0.0 <= inf.predict_toxicity_long("word " * 500 + "bad")["toxicity_score"] <= 1.0
