"""Inference API for the backend (DistilBERT <-> FastAPI contract).

Contract
--------
    >>> from ml.inference import predict_toxicity
    >>> predict_toxicity("some text")
    {"toxicity_score": 0.0312, "model_version": "distilbert-v1"}

* ``toxicity_score`` is the softmax probability of the "toxic" class, a float
  in [0, 1] rounded to 4 decimals.
* ``model_version`` comes from ``saved_model/model_metadata.json``.

Input length & error behaviour
------------------------------
* Text is cleaned with :func:`ml.preprocess.clean_text` and truncated to
  ``max_length`` tokens (256 by default; ~180-200 English words). Anything
  beyond that is ignored. Callers with long e-mails may use
  ``predict_toxicity_long`` which scores overlapping chunks and returns the max.
* ``None`` or a non-string input raises ``TypeError``.
* Empty / whitespace-only text (after cleaning) does not run the model and
  returns ``toxicity_score = 0.0``.
* If the saved model is missing, ``ModelNotAvailableError`` is raised on first
  use; the backend should catch it and report the service as degraded.
* The model is loaded once (lazily) and reused; loading is thread-safe.
"""

import json
import threading
from pathlib import Path
from typing import Dict, List, Optional

from ml import config
from ml.preprocess import clean_text


class ModelNotAvailableError(RuntimeError):
    """Raised when the fine-tuned model cannot be loaded from disk."""


class ToxicityClassifier:
    def __init__(self, model_dir: Optional[Path] = None, device: Optional[str] = None):
        self.model_dir = Path(model_dir or config.SAVED_MODEL_DIR)
        if not (self.model_dir / "config.json").exists():
            raise ModelNotAvailableError(
                f"No trained model found in {self.model_dir}. Run `python -m ml.train` "
                "or download the shared checkpoint into ml/saved_model/."
            )
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        meta_path = self.model_dir / config.METADATA_FILE
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        self.model_version: str = meta.get("model_version", config.MODEL_VERSION)
        self.max_length: int = int(meta.get("max_length", config.MAX_LENGTH))
        self.positive_index: int = int(meta.get("positive_label_index", 1))

        if device is None:
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.device = torch.device(device)
        self._torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(str(self.model_dir))
        self.model = AutoModelForSequenceClassification.from_pretrained(str(self.model_dir)).to(self.device)
        self.model.eval()

    def score_batch(self, texts: List[str], batch_size: int = 32) -> List[float]:
        cleaned = [clean_text(t) for t in texts]
        scores: List[float] = [0.0] * len(cleaned)
        idx = [i for i, t in enumerate(cleaned) if t]
        torch = self._torch
        for start in range(0, len(idx), batch_size):
            chunk = idx[start:start + batch_size]
            enc = self.tokenizer(
                [cleaned[i] for i in chunk],
                truncation=True,
                padding=True,
                max_length=self.max_length,
                return_tensors="pt",
            ).to(self.device)
            with torch.no_grad():
                probs = torch.softmax(self.model(**enc).logits, dim=-1)[:, self.positive_index]
            for i, p in zip(chunk, probs.cpu().tolist()):
                scores[i] = min(1.0, max(0.0, float(p)))
        return scores


_classifier: Optional[ToxicityClassifier] = None
_lock = threading.Lock()


def get_classifier() -> ToxicityClassifier:
    global _classifier
    if _classifier is None:
        with _lock:
            if _classifier is None:
                _classifier = ToxicityClassifier()
    return _classifier


def _validate(text) -> str:
    if text is None or not isinstance(text, str):
        raise TypeError(f"text must be a str, got {type(text).__name__}")
    return text


def _result(score: float, version: str) -> Dict:
    return {"toxicity_score": round(score, 4), "model_version": version}


def predict_toxicity(text: str) -> Dict:
    """Score one text. See module docstring for the full contract."""
    _validate(text)
    clf = get_classifier()
    if not clean_text(text):
        return _result(0.0, clf.model_version)
    return _result(clf.score_batch([text])[0], clf.model_version)


def predict_toxicity_batch(texts: List[str]) -> List[Dict]:
    for t in texts:
        _validate(t)
    clf = get_classifier()
    return [_result(s, clf.model_version) for s in clf.score_batch(list(texts))]


def predict_toxicity_long(text: str, chunk_words: int = 150, stride_words: int = 100) -> Dict:
    """Score long text (e.g. a full e-mail body) by max over overlapping word windows."""
    _validate(text)
    clf = get_classifier()
    words = clean_text(text).split()
    if not words:
        return _result(0.0, clf.model_version)
    chunks = [" ".join(words[i:i + chunk_words]) for i in range(0, max(len(words) - chunk_words, 0) + 1, stride_words)]
    if len(words) > chunk_words and (len(words) - chunk_words) % stride_words:
        chunks.append(" ".join(words[-chunk_words:]))
    return _result(max(clf.score_batch(chunks)), clf.model_version)


if __name__ == "__main__":
    import sys

    sample = " ".join(sys.argv[1:]) or "Have a great day!"
    print(predict_toxicity(sample))
