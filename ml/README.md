# ML — DistilBERT toxicity classifier (Member 1)

Binary toxicity classifier fine-tuned on the Jigsaw Toxic Comment Classification
dataset. A message is labelled toxic if **any** of the six Jigsaw labels
(`toxic, severe_toxic, obscene, threat, insult, identity_hate`) is set; the
original labels are kept in the split files for later multilabel work.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r ml/requirements.txt
```

Download `train.csv` from Kaggle (`jigsaw-toxic-comment-classification-challenge`)
into `ml/data/train.csv`. Data, splits and checkpoints are git-ignored.

## Pipeline (run from the repository root)

| Step | Command | Output |
|---|---|---|
| Audit + stratified splits | `python -m ml.dataset` | `ml/data/splits/{train,val,test}.csv`, `ml/results/data_audit.json` |
| Fine-tune DistilBERT | `python -m ml.train` | `ml/saved_model/` (model, tokenizer, `model_metadata.json`) |
| Quick smoke run (CPU) | `python -m ml.train --sample 5000 --epochs 1` | same |
| Evaluate on test | `python -m ml.evaluate` | `ml/results/distilbert_metrics.json` |
| Baseline + comparison | `python -m ml.baseline --compare` | `ml/results/baseline_metrics.json`, `comparison.txt` |
| Unit tests | `pytest tests/test_ml_pipeline.py` | — |

Defaults (from the development plan): AdamW, lr `2e-5`, batch size `16`,
`3` epochs, max length `256`, warmup 10%, seed `42`. The checkpoint with the
best validation F1 is kept. `--class-weighted` adds inverse-frequency loss
weights if recall on the toxic class is too low.

Leakage control: comments are normalised and de-duplicated **before** the
80/10/10 stratified split, so the same text cannot appear in two splits.

## Inference contract (for the backend)

```python
from ml.inference import predict_toxicity
predict_toxicity("some e-mail text")
# -> {"toxicity_score": <float in [0,1], 4 dp>, "model_version": "distilbert-v1"}
```

- Model loads once, lazily, thread-safe; no retraining needed.
- Input is cleaned (HTML/URLs/e-mails normalised) and truncated to 256 tokens.
  For long e-mail bodies use `predict_toxicity_long(text)` (max over windows).
- `None` / non-string → `TypeError`. Empty text → score `0.0` (model not run).
- Missing `ml/saved_model/` → `ModelNotAvailableError`; the backend should catch
  it and report degraded status rather than crash.
- Batch: `predict_toxicity_batch(list_of_texts)`.

Severity thresholds (Safe/Low/Medium/High) are applied by the backend, not
here. Use the validation threshold sweep in `distilbert_metrics.json` to pick
them — the 0.30 / 0.50 / 0.80 values in the plan are starting points only.

## Results

Full Jigsaw train set: 159,571 comments, 159,358 after removing 213 duplicates or empty
texts, split 127,486 / 15,936 / 15,936 (stratified). The toxic class is 10.2% of the data. Trained on an Apple M4 (MPS) with batch size 8 ×
gradient accumulation 2 (effective 16), 3 epochs, about 6 hours. Model version `distilbert-v1`.

### Test set (15,936 comments, threshold 0.5)

| Metric | TF-IDF + LogReg baseline | **DistilBERT** |
|---|---|---|
| Accuracy | 0.958 | **0.968** |
| Precision | 0.777 | **0.864** |
| Recall | **0.826** | 0.817 |
| F1 | 0.801 | **0.840** |
| ROC-AUC | 0.978 | **0.987** |
| PR-AUC | 0.894 | **0.929** |
| False positive rate | 2.68% | **1.46%** |
| Latency p50 / p95 (single message, CPU) | 0.7 / 2.0 ms | 15.4 / 34.6 ms |

DistilBERT confusion matrix: TN 14,107 · FP 209 · FN 296 · TP 1,324.
DistilBERT flags about **45% fewer clean messages** than the baseline (209 vs 384 false positives)
for almost the same recall. Latency is well within the plan's real-time target.

### Training history (validation)

| Epoch | Train loss | Precision | Recall | F1 | ROC-AUC |
|---|---|---|---|---|---|
| 1 | 0.121 | 0.768 | 0.883 | 0.822 | 0.987 |
| **2 (kept)** | 0.071 | 0.866 | 0.831 | **0.848** | 0.988 |
| 3 | 0.040 | 0.845 | 0.839 | 0.842 | 0.987 |

Epoch 3 starts to overfit (training loss falls, validation F1 drops), so the epoch 2 checkpoint is kept.

### Threshold choice (validation sweep)

| Threshold | Precision | Recall | F1 | FPR |
|---|---|---|---|---|
| 0.30 | 0.840 | 0.851 | 0.845 | 1.83% |
| 0.50 | 0.866 | 0.831 | 0.848 | 1.45% |
| 0.80 | 0.897 | 0.786 | 0.838 | 1.02% |

F1 is flat between 0.30 and 0.60, so the plan's thresholds hold up. A score of 0.30 or more
(warn) catches 85% of toxic messages, and 0.80 or more (restrict) is right about 90% of the
time. The backend keeps 0.30 / 0.50 / 0.80.

### Limitations

- Trained on Wikipedia talk-page comments, not e-mail. Phrasing in e-mails, especially
  sarcasm and quoted text, may score differently.
- English only. The label is binary (any of the six Jigsaw labels), so the score does not
  say *which* kind of toxicity.
- Identity terms can raise scores (a known Jigsaw bias). Review
  `ml/results/false_positives.csv` (git-ignored, created by `ml.evaluate`).

Raw numbers: `ml/results/{distilbert_metrics,baseline_metrics,training_history,data_audit}.json`
and `comparison.txt`.

## Sharing the trained model

`ml/saved_model/` (~260 MB) is not committed. Download the trained model
(`distilbert-v1`, best epoch 2) from Google Drive:

https://drive.google.com/file/d/1A0HJRvr0ywCvelhAJIgd3AI_HXZG5nrQ/view?usp=sharing

```bash
cd ml && unzip saved_model.zip   # creates ml/saved_model/
```

`predict_toxicity` then loads it without retraining. Check that
`ml/saved_model/model_metadata.json` reports `"model_version": "distilbert-v1"`.
