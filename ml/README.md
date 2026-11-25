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

No numbers are committed until real experiments are run. After training, copy
the key figures from `ml/results/*.json` here (accuracy, precision, recall, F1,
ROC-AUC, confusion matrix, latency p50/p95, baseline comparison).

## Sharing the trained model

`ml/saved_model/` (~260 MB) is not committed. Share it via Google Drive or the
Hugging Face Hub and unzip into `ml/saved_model/`; `predict_toxicity` will load
it without retraining.
