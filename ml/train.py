"""Fine-tune DistilBERT for binary toxicity classification.

Defaults follow the development plan: AdamW, lr 2e-5, batch size 16, 3 epochs,
max length 256. The checkpoint with the best validation F1 is saved to
``ml/saved_model/`` together with the tokenizer and ``model_metadata.json``.

Examples::

    python -m ml.train
    python -m ml.train --epochs 2 --lr 3e-5
    python -m ml.train --sample 5000 --epochs 1      # quick smoke run on CPU
"""

import argparse
import json
import random
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ml import config
from ml.dataset import load_split
from ml.metrics import classification_metrics


def set_seed(seed: int) -> None:
    import torch

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def get_device():
    import torch

    if torch.cuda.is_available():
        return torch.device("cuda")
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def predict_scores(model, loader, device):
    """Return (labels, positive-class probabilities) for a DataLoader."""
    import torch

    model.eval()
    labels, scores = [], []
    with torch.no_grad():
        for batch in loader:
            y = batch.pop("labels")
            batch = {k: v.to(device) for k, v in batch.items()}
            logits = model(**batch).logits
            probs = torch.softmax(logits, dim=-1)[:, 1]
            scores.extend(probs.cpu().tolist())
            labels.extend(y.tolist())
    return labels, scores


def _maybe_sample(df, n, seed):
    if not n or n >= len(df):
        return df
    # Keep class balance roughly intact when sub-sampling.
    from sklearn.model_selection import train_test_split

    sample, _ = train_test_split(df, train_size=n, stratify=df[config.TARGET_COLUMN], random_state=seed)
    return sample


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Fine-tune DistilBERT on Jigsaw (binary).")
    parser.add_argument("--model-name", default=config.PRETRAINED_MODEL_NAME)
    parser.add_argument("--output-dir", type=Path, default=config.SAVED_MODEL_DIR)
    parser.add_argument("--model-version", default=config.MODEL_VERSION)
    parser.add_argument("--epochs", type=int, default=config.EPOCHS)
    parser.add_argument("--batch-size", type=int, default=config.BATCH_SIZE)
    parser.add_argument("--lr", type=float, default=config.LEARNING_RATE)
    parser.add_argument("--max-length", type=int, default=config.MAX_LENGTH)
    parser.add_argument("--weight-decay", type=float, default=config.WEIGHT_DECAY)
    parser.add_argument("--warmup-ratio", type=float, default=config.WARMUP_RATIO)
    parser.add_argument("--seed", type=int, default=config.SEED)
    parser.add_argument("--sample", type=int, default=0, help="Sub-sample N training rows (smoke tests).")
    parser.add_argument(
        "--grad-accum", type=int, default=1,
        help="Accumulate gradients over N batches. Use --batch-size 8 --grad-accum 2 to keep an "
             "effective batch of 16 with half the memory.",
    )
    parser.add_argument(
        "--class-weighted",
        action="store_true",
        help="Weight the loss by inverse class frequency (helps recall on the minority toxic class).",
    )
    args = parser.parse_args(argv)

    import torch
    from torch.utils.data import DataLoader
    from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

    from ml.preprocess import ToxicityDataset, make_collate_fn

    set_seed(args.seed)
    device = get_device()
    print(f"Device: {device}")

    train_df = _maybe_sample(load_split("train"), args.sample, args.seed)
    val_df = _maybe_sample(load_split("val"), args.sample // 4 if args.sample else 0, args.seed)
    print(f"Train rows: {len(train_df)}  Val rows: {len(val_df)}")

    tokenizer = AutoTokenizer.from_pretrained(args.model_name)
    model = AutoModelForSequenceClassification.from_pretrained(
        args.model_name,
        num_labels=2,
        id2label={0: "non_toxic", 1: "toxic"},
        label2id={"non_toxic": 0, "toxic": 1},
    ).to(device)

    collate = make_collate_fn(tokenizer, args.max_length)
    train_ds = ToxicityDataset(train_df[config.TEXT_COLUMN].tolist(), train_df[config.TARGET_COLUMN].tolist())
    val_ds = ToxicityDataset(val_df[config.TEXT_COLUMN].tolist(), val_df[config.TARGET_COLUMN].tolist())
    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True, collate_fn=collate)
    val_loader = DataLoader(val_ds, batch_size=args.batch_size * 2, shuffle=False, collate_fn=collate)

    no_decay = ("bias", "LayerNorm.weight")
    params = [
        {"params": [p for n, p in model.named_parameters() if not any(nd in n for nd in no_decay)],
         "weight_decay": args.weight_decay},
        {"params": [p for n, p in model.named_parameters() if any(nd in n for nd in no_decay)],
         "weight_decay": 0.0},
    ]
    optimizer = torch.optim.AdamW(params, lr=args.lr)
    grad_accum = max(1, args.grad_accum)
    total_steps = -(-len(train_loader) // grad_accum) * args.epochs  # optimizer steps
    scheduler = get_linear_schedule_with_warmup(
        optimizer, num_warmup_steps=int(total_steps * args.warmup_ratio), num_training_steps=total_steps
    )

    loss_weight = None
    if args.class_weighted:
        pos_rate = float(train_df[config.TARGET_COLUMN].mean())
        loss_weight = torch.tensor([1.0, (1 - pos_rate) / max(pos_rate, 1e-6)], dtype=torch.float, device=device)
        print(f"Using class weights: {loss_weight.tolist()}")
    loss_fn = torch.nn.CrossEntropyLoss(weight=loss_weight)

    best_f1, history = -1.0, []
    args.output_dir.mkdir(parents=True, exist_ok=True)

    for epoch in range(1, args.epochs + 1):
        model.train()
        running = 0.0
        for step, batch in enumerate(train_loader, start=1):
            labels = batch.pop("labels").to(device)
            batch = {k: v.to(device) for k, v in batch.items()}
            logits = model(**batch).logits
            loss = loss_fn(logits, labels)
            (loss / grad_accum).backward()
            if step % grad_accum == 0 or step == len(train_loader):
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()
                scheduler.step()
                optimizer.zero_grad(set_to_none=True)
            running += loss.item()
            del logits, loss, batch, labels
            if device.type == "mps" and step % 50 == 0:
                torch.mps.empty_cache()  # release cached MPS buffers; prevents slow OOM growth
            if step % 200 == 0:
                print(f"epoch {epoch} step {step}/{len(train_loader)} loss {running / step:.4f}")

        if device.type == "mps":
            torch.mps.empty_cache()
        y_val, s_val = predict_scores(model, val_loader, device)
        val_metrics = classification_metrics(y_val, s_val, threshold=0.5)
        val_metrics["epoch"] = epoch
        val_metrics["train_loss"] = running / max(len(train_loader), 1)
        history.append(val_metrics)
        print(
            f"epoch {epoch}: val F1 {val_metrics['f1']:.4f} P {val_metrics['precision']:.4f} "
            f"R {val_metrics['recall']:.4f} AUC {val_metrics.get('roc_auc', float('nan')):.4f}"
        )

        if val_metrics["f1"] > best_f1:
            best_f1 = val_metrics["f1"]
            model.save_pretrained(args.output_dir)
            tokenizer.save_pretrained(args.output_dir)
            metadata = {
                "model_version": args.model_version,
                "base_model": args.model_name,
                "max_length": args.max_length,
                "positive_label_index": 1,
                "best_epoch": epoch,
                "best_val_f1": best_f1,
                "hyperparameters": {
                    "epochs": args.epochs, "batch_size": args.batch_size, "lr": args.lr,
                    "weight_decay": args.weight_decay, "warmup_ratio": args.warmup_ratio,
                    "seed": args.seed, "sample": args.sample, "class_weighted": args.class_weighted,
                    "grad_accum": grad_accum,
                },
                "trained_at": datetime.now(timezone.utc).isoformat(),
            }
            (args.output_dir / config.METADATA_FILE).write_text(json.dumps(metadata, indent=2))
            print(f"Saved new best model to {args.output_dir}")

    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (config.RESULTS_DIR / "training_history.json").write_text(json.dumps(history, indent=2))
    print(f"Done. Best val F1 = {best_f1:.4f}")


if __name__ == "__main__":
    main()
