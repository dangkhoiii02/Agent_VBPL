# -*- coding: utf-8 -*-
"""
PhoBERT NER Training — Fine-tune PhoBERT cho token classification (BIO tagging).

Sử dụng:
    python src/training/train_phobert_ner.py \\
        --data-dir data/labeled/ \\
        --output-dir data/models/phobert-ner/ \\
        --epochs 10 --batch-size 16
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import torch
import torch.nn as nn
from torch.utils.data import Dataset, DataLoader
from torch.optim import AdamW

# Thêm project root vào path
PROJECT_ROOT = str(Path(__file__).parent.parent.parent)
sys.path.insert(0, PROJECT_ROOT)


# =============================================================================
# DATASET
# =============================================================================

class NERDataset(Dataset):
    """Dataset cho PhoBERT NER (token classification) — pre-tokenized."""

    def __init__(
        self,
        data_path: str,
        tokenizer,
        label2id: Dict[str, int],
        max_length: int = 256,
    ):
        with open(data_path, "r", encoding="utf-8") as f:
            raw_samples = json.load(f)

        self.max_length = max_length

        # Pre-tokenize tất cả samples một lần
        print(f"   ⚙️  Pre-tokenizing {len(raw_samples)} samples (max_length={max_length})...")
        self.cached = []
        for i, sample in enumerate(raw_samples):
            encoded = self._encode_sample(sample, tokenizer, label2id, max_length)
            if encoded is not None:
                self.cached.append(encoded)
            if (i + 1) % 2000 == 0:
                print(f"      {i+1}/{len(raw_samples)} done")
        print(f"   ✅ Cached {len(self.cached)} samples")

    @staticmethod
    def _encode_sample(sample, tokenizer, label2id, max_length):
        tokens = sample["tokens"]
        labels = sample["labels"]

        input_ids = [tokenizer.cls_token_id]
        label_ids = [-100]

        for word, label in zip(tokens, labels):
            word_token_ids = tokenizer.encode(word, add_special_tokens=False)
            if not word_token_ids:
                continue
            input_ids.extend(word_token_ids)
            label_ids.append(label2id.get(label, 0))
            for _ in range(1, len(word_token_ids)):
                label_ids.append(-100)

        # Truncate
        if len(input_ids) > max_length - 1:
            input_ids = input_ids[:max_length - 1]
            label_ids = label_ids[:max_length - 1]

        input_ids.append(tokenizer.sep_token_id)
        label_ids.append(-100)

        pad_len = max_length - len(input_ids)
        attention_mask = [1] * len(input_ids) + [0] * pad_len
        input_ids = input_ids + [tokenizer.pad_token_id] * pad_len
        label_ids = label_ids + [-100] * pad_len

        return {
            "input_ids": torch.tensor(input_ids, dtype=torch.long),
            "attention_mask": torch.tensor(attention_mask, dtype=torch.long),
            "labels": torch.tensor(label_ids, dtype=torch.long),
        }

    def __len__(self):
        return len(self.cached)

    def __getitem__(self, idx):
        return self.cached[idx]


# =============================================================================
# MODEL
# =============================================================================

def create_model(model_name: str, num_labels: int, device: str):
    """Load PhoBERT + thêm classification head."""
    from transformers import AutoModelForTokenClassification, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForTokenClassification.from_pretrained(
        model_name,
        num_labels=num_labels,
        ignore_mismatched_sizes=True,
    )
    model = model.to(device)

    return model, tokenizer


# =============================================================================
# EVALUATION
# =============================================================================

def compute_metrics(
    predictions: torch.Tensor,
    labels: torch.Tensor,
    id2label: Dict[int, str],
) -> Dict:
    """Tính F1-score cho mỗi entity type."""
    preds = predictions.argmax(dim=-1).cpu().numpy()
    labels_np = labels.cpu().numpy()

    # Flatten
    flat_preds = []
    flat_labels = []

    for pred_seq, label_seq in zip(preds, labels_np):
        for p, l in zip(pred_seq, label_seq):
            if l != -100:  # Bỏ qua padding
                flat_preds.append(p)
                flat_labels.append(l)

    if not flat_preds:
        return {"accuracy": 0.0, "f1_macro": 0.0}

    # Accuracy
    correct = sum(p == l for p, l in zip(flat_preds, flat_labels))
    accuracy = correct / len(flat_preds) if flat_preds else 0

    # Per-entity F1
    entity_types = set()
    for label_id in set(flat_labels):
        label = id2label.get(label_id, "O")
        if label.startswith("B-"):
            entity_types.add(label[2:])

    entity_f1 = {}
    for entity in entity_types:
        b_id = None
        i_id = None
        for lid, lname in id2label.items():
            if lname == f"B-{entity}":
                b_id = lid
            elif lname == f"I-{entity}":
                i_id = lid

        # TP, FP, FN cho entity này
        tp = fp = fn = 0
        entity_ids = set(x for x in [b_id, i_id] if x is not None)
        
        for p, l in zip(flat_preds, flat_labels):
            p_is_entity = p in entity_ids
            l_is_entity = l in entity_ids
            
            if p_is_entity and l_is_entity:
                tp += 1
            elif p_is_entity and not l_is_entity:
                fp += 1
            elif not p_is_entity and l_is_entity:
                fn += 1

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0
        entity_f1[entity] = {"precision": precision, "recall": recall, "f1": f1}

    # Macro F1
    f1_values = [v["f1"] for v in entity_f1.values()]
    f1_macro = sum(f1_values) / len(f1_values) if f1_values else 0

    return {
        "accuracy": round(accuracy, 4),
        "f1_macro": round(f1_macro, 4),
        "entity_f1": entity_f1,
    }


# =============================================================================
# TRAINING LOOP
# =============================================================================

def train(
    model,
    tokenizer,
    train_loader: DataLoader,
    val_loader: DataLoader,
    id2label: Dict[int, str],
    output_dir: str,
    epochs: int = 10,
    lr: float = 5e-5,
    patience: int = 3,
    device: str = "cpu",
    verbose: bool = True,
):
    """Training loop với early stopping."""
    optimizer = AdamW(model.parameters(), lr=lr, weight_decay=0.01)

    best_f1 = 0.0
    patience_counter = 0
    training_log = []

    for epoch in range(epochs):
        # --- Train ---
        model.train()
        total_loss = 0
        num_batches = 0

        for batch in train_loader:
            input_ids = batch["input_ids"].to(device)
            attention_mask = batch["attention_mask"].to(device)
            labels = batch["labels"].to(device)

            outputs = model(
                input_ids=input_ids,
                attention_mask=attention_mask,
                labels=labels,
            )

            loss = outputs.loss
            total_loss += loss.item()
            num_batches += 1

            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()
            optimizer.zero_grad()

        avg_train_loss = total_loss / max(num_batches, 1)

        # --- Eval ---
        model.eval()
        all_preds = []
        all_labels = []
        total_val_loss = 0
        val_batches = 0

        with torch.no_grad():
            for batch in val_loader:
                input_ids = batch["input_ids"].to(device)
                attention_mask = batch["attention_mask"].to(device)
                labels = batch["labels"].to(device)

                outputs = model(
                    input_ids=input_ids,
                    attention_mask=attention_mask,
                    labels=labels,
                )

                total_val_loss += outputs.loss.item()
                val_batches += 1
                all_preds.append(outputs.logits)
                all_labels.append(labels)

        avg_val_loss = total_val_loss / max(val_batches, 1)

        # Compute metrics
        all_preds_cat = torch.cat(all_preds, dim=0)
        all_labels_cat = torch.cat(all_labels, dim=0)
        metrics = compute_metrics(all_preds_cat, all_labels_cat, id2label)

        epoch_log = {
            "epoch": epoch + 1,
            "train_loss": round(avg_train_loss, 4),
            "val_loss": round(avg_val_loss, 4),
            **metrics,
        }
        training_log.append(epoch_log)

        if verbose:
            print(f"\n📊 Epoch {epoch + 1}/{epochs}")
            print(f"   Train Loss: {avg_train_loss:.4f}")
            print(f"   Val Loss:   {avg_val_loss:.4f}")
            print(f"   Accuracy:   {metrics['accuracy']:.4f}")
            print(f"   F1 Macro:   {metrics['f1_macro']:.4f}")
            if "entity_f1" in metrics:
                for entity, scores in metrics["entity_f1"].items():
                    print(f"   {entity:20s} P={scores['precision']:.3f} R={scores['recall']:.3f} F1={scores['f1']:.3f}")

        # --- Early Stopping ---
        current_f1 = metrics["f1_macro"]
        if current_f1 > best_f1:
            best_f1 = current_f1
            patience_counter = 0

            # Save best model
            os.makedirs(output_dir, exist_ok=True)
            model.save_pretrained(output_dir)
            tokenizer.save_pretrained(output_dir)

            # Save metadata
            meta = {
                "best_epoch": epoch + 1,
                "best_f1": best_f1,
                "id2label": id2label,
                "label2id": {v: k for k, v in id2label.items()},
            }
            with open(os.path.join(output_dir, "training_meta.json"), "w") as f:
                json.dump(meta, f, ensure_ascii=False, indent=2)

            if verbose:
                print(f"   💾 Model saved (best F1: {best_f1:.4f})")
        else:
            patience_counter += 1
            if verbose:
                print(f"   ⏳ No improvement ({patience_counter}/{patience})")

            if patience_counter >= patience:
                if verbose:
                    print(f"\n🛑 Early stopping at epoch {epoch + 1}")
                break

    # Save training log
    log_path = os.path.join(output_dir, "training_log.json")
    with open(log_path, "w") as f:
        json.dump(training_log, f, ensure_ascii=False, indent=2)

    if verbose:
        print(f"\n✅ Training hoàn tất!")
        print(f"   Best F1:      {best_f1:.4f}")
        print(f"   Model dir:    {output_dir}")
        print(f"   Training log: {log_path}")

    return best_f1


# =============================================================================
# CLI
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="PhoBERT NER Training cho Siêu dữ liệu Pháp luật"
    )
    parser.add_argument(
        "--data-dir", "-d",
        default="data/labeled",
        help="Thư mục chứa train.json và val.json",
    )
    parser.add_argument(
        "--output-dir", "-o",
        default="data/models/phobert-ner",
        help="Thư mục lưu model",
    )
    parser.add_argument(
        "--model-name",
        default="vinai/phobert-base-v2",
        help="Tên model PhoBERT (mặc định: vinai/phobert-base-v2)",
    )
    parser.add_argument(
        "--epochs", "-e",
        type=int,
        default=10,
        help="Số epoch (mặc định: 10)",
    )
    parser.add_argument(
        "--batch-size", "-b",
        type=int,
        default=16,
        help="Batch size (mặc định: 16)",
    )
    parser.add_argument(
        "--lr",
        type=float,
        default=5e-5,
        help="Learning rate (mặc định: 5e-5)",
    )
    parser.add_argument(
        "--patience",
        type=int,
        default=3,
        help="Early stopping patience (mặc định: 3)",
    )
    parser.add_argument(
        "--max-length",
        type=int,
        default=256,
        help="Max token length (mặc định: 256)",
    )

    args = parser.parse_args()

    # --- Device ---
    if torch.backends.mps.is_available():
        device = "mps"
    elif torch.cuda.is_available():
        device = "cuda"
    else:
        device = "cpu"
    print(f"🖥  Device: {device}")

    # --- Load metadata ---
    meta_path = os.path.join(args.data_dir, "metadata.json")
    with open(meta_path, "r", encoding="utf-8") as f:
        metadata = json.load(f)

    label2id = {k: int(v) for k, v in metadata["label2id"].items()}
    id2label = {int(k): v for k, v in metadata["id2label"].items()}
    num_labels = metadata["num_labels"]

    print(f"📋 Labels: {num_labels} ({', '.join(metadata['labels'])})")

    # --- Load model ---
    print(f"\n🤖 Loading {args.model_name}...")
    model, tokenizer = create_model(args.model_name, num_labels, device)

    # --- Load data ---
    print(f"📂 Loading dataset từ {args.data_dir}...")

    train_dataset = NERDataset(
        os.path.join(args.data_dir, "train.json"),
        tokenizer, label2id, args.max_length,
    )
    val_dataset = NERDataset(
        os.path.join(args.data_dir, "val.json"),
        tokenizer, label2id, args.max_length,
    )

    print(f"   Train: {len(train_dataset)} samples")
    print(f"   Val:   {len(val_dataset)} samples")

    train_loader = DataLoader(
        train_dataset, batch_size=args.batch_size, shuffle=True,
        num_workers=0,
    )
    val_loader = DataLoader(
        val_dataset, batch_size=args.batch_size, shuffle=False,
        num_workers=0,
    )

    # --- Train ---
    print(f"\n🚀 Bắt đầu training...")
    print(f"   Epochs:     {args.epochs}")
    print(f"   Batch size: {args.batch_size}")
    print(f"   LR:         {args.lr}")
    print(f"   Patience:   {args.patience}")

    start_time = time.time()

    best_f1 = train(
        model=model,
        tokenizer=tokenizer,
        train_loader=train_loader,
        val_loader=val_loader,
        id2label=id2label,
        output_dir=args.output_dir,
        epochs=args.epochs,
        lr=args.lr,
        patience=args.patience,
        device=device,
    )

    elapsed = time.time() - start_time
    print(f"\n⏱  Thời gian training: {elapsed / 60:.1f} phút")
    print(f"🏆 Best F1: {best_f1:.4f}")


if __name__ == "__main__":
    main()
