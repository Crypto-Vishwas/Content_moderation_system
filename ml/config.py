"""Shared configuration for the ML pipeline (Member 1 — AI/ML Engineer).

All paths are resolved relative to the ``ml/`` directory so scripts can be run
from the repository root (``python -m ml.train``) or from inside ``ml/``.
Values can be overridden with environment variables where noted.
"""

import os
from pathlib import Path

ML_DIR = Path(__file__).resolve().parent

# Data -----------------------------------------------------------------------
DATA_DIR = Path(os.getenv("ML_DATA_DIR", ML_DIR / "data"))
RAW_TRAIN_CSV = DATA_DIR / "train.csv"          # Jigsaw train.csv (Kaggle)
SPLITS_DIR = DATA_DIR / "splits"                # train/val/test CSVs written by dataset.py

TEXT_COLUMN = "comment_text"
LABEL_COLUMNS = ["toxic", "severe_toxic", "obscene", "threat", "insult", "identity_hate"]
TARGET_COLUMN = "is_toxic"                      # binary target: 1 if any label is positive

# Model ----------------------------------------------------------------------
PRETRAINED_MODEL_NAME = os.getenv("ML_PRETRAINED_MODEL", "distilbert-base-uncased")
SAVED_MODEL_DIR = Path(os.getenv("ML_SAVED_MODEL_DIR", ML_DIR / "saved_model"))
MODEL_VERSION = os.getenv("ML_MODEL_VERSION", "distilbert-v1")
METADATA_FILE = "model_metadata.json"

# Training defaults (from the development plan; tune on validation data) -----
MAX_LENGTH = 256
BATCH_SIZE = 16
LEARNING_RATE = 2e-5
EPOCHS = 3
WEIGHT_DECAY = 0.01
WARMUP_RATIO = 0.1
SEED = 42

# Split ratios (stratified) ----------------------------------------------------
VAL_SIZE = 0.10
TEST_SIZE = 0.10

# Results --------------------------------------------------------------------
RESULTS_DIR = ML_DIR / "results"
