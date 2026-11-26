"""Text cleaning and DistilBERT tokenization.

``clean_text`` is intentionally light: DistilBERT (uncased) handles casing and
punctuation itself, so we only normalise whitespace, strip HTML remnants that
come from email bodies, and replace URLs/e-mail addresses with placeholders so
the model does not learn from specific links.

The same ``clean_text`` is used for training, evaluation and inference so the
model always sees text processed the same way.
"""

import html
import re
from typing import List, Optional, Sequence

_URL_RE = re.compile(r"(https?://\S+|www\.\S+)", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def clean_text(text: Optional[str]) -> str:
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    text = html.unescape(text)
    text = _TAG_RE.sub(" ", text)
    text = _URL_RE.sub(" [URL] ", text)
    text = _EMAIL_RE.sub(" [EMAIL] ", text)
    text = _WS_RE.sub(" ", text)
    return text.strip()


def get_tokenizer(name_or_path: Optional[str] = None):
    from transformers import AutoTokenizer

    from ml import config

    return AutoTokenizer.from_pretrained(str(name_or_path or config.PRETRAINED_MODEL_NAME))


def tokenize(texts: Sequence[str], tokenizer, max_length: int = 256, return_tensors: Optional[str] = "pt"):
    """Tokenize to input IDs + attention masks with truncation and padding."""
    return tokenizer(
        [clean_text(t) for t in texts],
        truncation=True,
        padding=True,
        max_length=max_length,
        return_tensors=return_tensors,
    )


class ToxicityDataset:
    """Torch-compatible dataset; tokenizes lazily per batch via ``collate``.

    Tokenizing per batch (dynamic padding) is faster and uses less memory than
    padding every comment to ``max_length`` up front.
    """

    def __init__(self, texts: List[str], labels: Optional[List[int]] = None):
        self.texts = [clean_text(t) for t in texts]
        self.labels = None if labels is None else [int(x) for x in labels]

    def __len__(self) -> int:
        return len(self.texts)

    def __getitem__(self, idx: int):
        item = {"text": self.texts[idx]}
        if self.labels is not None:
            item["label"] = self.labels[idx]
        return item


def make_collate_fn(tokenizer, max_length: int = 256, pad_to_multiple_of: Optional[int] = 64):
    """Dynamic padding, rounded up to a multiple of ``pad_to_multiple_of``.

    Rounding keeps the number of distinct tensor shapes small (4 shapes for
    max_length 256). Apple MPS caches buffers per shape, so unbounded shape
    variety makes memory grow until it runs out.
    """
    import torch

    def collate(batch):
        enc = tokenizer(
            [b["text"] for b in batch],
            truncation=True,
            padding=True,
            max_length=max_length,
            pad_to_multiple_of=pad_to_multiple_of,
            return_tensors="pt",
        )
        if "label" in batch[0]:
            enc["labels"] = torch.tensor([b["label"] for b in batch], dtype=torch.long)
        return enc

    return collate
