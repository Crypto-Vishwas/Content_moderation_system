"""Dataset loading, auditing and stratified splitting for Jigsaw Toxic Comments.

Usage
-----
1. Download ``train.csv`` from the Kaggle competition
   "jigsaw-toxic-comment-classification-challenge" and place it at
   ``ml/data/train.csv``::

       kaggle competitions download -c jigsaw-toxic-comment-classification-challenge -p ml/data
       unzip ml/data/jigsaw-toxic-comment-classification-challenge.zip -d ml/data
       unzip ml/data/train.csv.zip -d ml/data

2. Audit the data and write splits::

       python -m ml.dataset            # audit + write ml/data/splits/{train,val,test}.csv
       python -m ml.dataset --audit-only

The six original labels are kept in the split files so multilabel work can be
done later; the binary target ``is_toxic`` is 1 when any label is positive.
"""

import argparse
import json
from pathlib import Path
from typing import Dict, Optional, Tuple

import pandas as pd
from sklearn.model_selection import train_test_split

from ml import config
from ml.preprocess import clean_text


def load_raw(path: Optional[Path] = None) -> pd.DataFrame:
    path = Path(path or config.RAW_TRAIN_CSV)
    if not path.exists():
        raise FileNotFoundError(
            f"Jigsaw train.csv not found at {path}. See the docstring of ml/dataset.py "
            "for download instructions."
        )
    df = pd.read_csv(path)
    missing_cols = [c for c in [config.TEXT_COLUMN, *config.LABEL_COLUMNS] if c not in df.columns]
    if missing_cols:
        raise ValueError(f"train.csv is missing expected columns: {missing_cols}")
    return df


def add_binary_target(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df[config.TARGET_COLUMN] = (df[config.LABEL_COLUMNS].sum(axis=1) > 0).astype(int)
    return df


def audit(df: pd.DataFrame) -> Dict:
    """Return a JSON-serialisable audit report: missing values, duplicates, imbalance."""
    text = df[config.TEXT_COLUMN]
    normalized = text.fillna("").map(clean_text)
    report = {
        "n_rows": int(len(df)),
        "missing_values": {c: int(v) for c, v in df.isna().sum().items() if v > 0},
        "empty_texts_after_cleaning": int((normalized == "").sum()),
        "duplicate_ids": int(df["id"].duplicated().sum()) if "id" in df.columns else None,
        "duplicate_texts_exact": int(text.duplicated().sum()),
        "duplicate_texts_normalized": int(normalized.duplicated().sum()),
        "label_positive_counts": {c: int(df[c].sum()) for c in config.LABEL_COLUMNS},
        "label_positive_rate": {c: round(float(df[c].mean()), 4) for c in config.LABEL_COLUMNS},
    }
    if config.TARGET_COLUMN in df.columns:
        pos = int(df[config.TARGET_COLUMN].sum())
        report["binary_target"] = {
            "positive": pos,
            "negative": int(len(df) - pos),
            "positive_rate": round(pos / max(len(df), 1), 4),
        }
    lengths = normalized.str.split().str.len()
    report["word_length"] = {
        "mean": round(float(lengths.mean()), 1),
        "median": float(lengths.median()),
        "p95": float(lengths.quantile(0.95)),
        "max": int(lengths.max()),
    }
    return report


def clean_and_deduplicate(df: pd.DataFrame) -> pd.DataFrame:
    """Drop missing/empty texts and duplicate texts.

    Duplicates are removed *before* splitting so the same comment cannot appear
    in both train and test (leakage). When duplicates disagree on labels we keep
    the label-wise maximum (a comment flagged toxic once stays toxic).
    """
    df = df.dropna(subset=[config.TEXT_COLUMN]).copy()
    df["_norm"] = df[config.TEXT_COLUMN].map(clean_text)
    df = df[df["_norm"] != ""]
    agg = {c: "max" for c in config.LABEL_COLUMNS}
    agg[config.TEXT_COLUMN] = "first"
    if "id" in df.columns:
        agg["id"] = "first"
    df = df.groupby("_norm", as_index=False, sort=False).agg(agg)
    df = df.drop(columns=["_norm"])
    return add_binary_target(df)


def stratified_split(
    df: pd.DataFrame,
    val_size: float = config.VAL_SIZE,
    test_size: float = config.TEST_SIZE,
    seed: int = config.SEED,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    y = df[config.TARGET_COLUMN]
    train_val, test = train_test_split(df, test_size=test_size, stratify=y, random_state=seed)
    relative_val = val_size / (1.0 - test_size)
    train, val = train_test_split(
        train_val,
        test_size=relative_val,
        stratify=train_val[config.TARGET_COLUMN],
        random_state=seed,
    )
    return train.reset_index(drop=True), val.reset_index(drop=True), test.reset_index(drop=True)


def load_split(name: str, splits_dir: Optional[Path] = None) -> pd.DataFrame:
    """Load ``train``, ``val`` or ``test`` written by :func:`main`."""
    path = Path(splits_dir or config.SPLITS_DIR) / f"{name}.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run `python -m ml.dataset` first.")
    df = pd.read_csv(path)
    df[config.TEXT_COLUMN] = df[config.TEXT_COLUMN].fillna("")
    return df


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Audit Jigsaw data and create stratified splits.")
    parser.add_argument("--input", type=Path, default=config.RAW_TRAIN_CSV)
    parser.add_argument("--out-dir", type=Path, default=config.SPLITS_DIR)
    parser.add_argument("--audit-only", action="store_true")
    parser.add_argument("--seed", type=int, default=config.SEED)
    args = parser.parse_args(argv)

    raw = add_binary_target(load_raw(args.input))
    report = {"raw": audit(raw)}

    if not args.audit_only:
        clean = clean_and_deduplicate(raw)
        train, val, test = stratified_split(clean, seed=args.seed)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        for name, part in (("train", train), ("val", val), ("test", test)):
            part.to_csv(args.out_dir / f"{name}.csv", index=False)
        report["after_cleaning"] = {"n_rows": int(len(clean)), "rows_removed": int(len(raw) - len(clean))}
        report["splits"] = {
            name: {"n_rows": int(len(part)), "positive_rate": round(float(part[config.TARGET_COLUMN].mean()), 4)}
            for name, part in (("train", train), ("val", val), ("test", test))
        }

    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = config.RESULTS_DIR / "data_audit.json"
    out.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    print(f"\nAudit written to {out}")


if __name__ == "__main__":
    main()
