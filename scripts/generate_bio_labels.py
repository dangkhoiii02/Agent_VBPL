# -*- coding: utf-8 -*-
"""
BIO Label Generator — Tự động tạo dataset BIO-tagged cho PhoBERT NER.

Sử dụng distant supervision: match string từ thuoc_tinh JSON vào text.
Hỗ trợ 3 nguồn dữ liệu:
1. File .docx (từ crawled_files/)
2. File .txt (từ data_dataset_text/)
3. Tạo text giả lập từ JSON metadata (khi không có file)

Output: data/labeled/train.json, data/labeled/val.json
"""

import argparse
import json
import os
import re
import sys
import random
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Thêm project root vào path
PROJECT_ROOT = str(Path(__file__).parent.parent)
sys.path.insert(0, PROJECT_ROOT)

# =============================================================================
# BIO LABEL DEFINITIONS
# =============================================================================

LABEL_MAP = {
    "so_ky_hieu": "SO_HIEU",
    "ngay_ban_hanh": "NGAY_BAN_HANH",
    "loai_van_ban": "LOAI_VAN_BAN",
    "co_quan_ban_hanh": "CO_QUAN",
    "chuc_danh": "CHUC_DANH",
    "nguoi_ky": "NGUOI_KY",
}

ALL_LABELS = ["O"]
for entity in LABEL_MAP.values():
    ALL_LABELS.append(f"B-{entity}")
    ALL_LABELS.append(f"I-{entity}")

LABEL2ID = {label: idx for idx, label in enumerate(ALL_LABELS)}
ID2LABEL = {idx: label for label, idx in LABEL2ID.items()}


# =============================================================================
# TEXT UTILITIES
# =============================================================================

def normalize(text: str) -> str:
    """Chuẩn hóa Unicode NFC + whitespace."""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\xa0", " ").replace("\t", " ")
    text = re.sub(r"  +", " ", text)
    return text.strip()


def simple_tokenize(text: str) -> List[str]:
    """
    Tokenize đơn giản theo khoảng trắng + tách dấu câu.
    Phù hợp cho Vietnamese text trước khi đưa vào PhoBERT tokenizer.
    """
    text = normalize(text)
    # Tách dấu câu ra khỏi từ
    text = re.sub(r'([.,;:!?()"\[\]{}])', r' \1 ', text)
    tokens = text.split()
    return [t for t in tokens if t.strip()]


# =============================================================================
# BIO LABELING LOGIC
# =============================================================================

def find_entity_spans(tokens: List[str], entity_value: str) -> List[Tuple[int, int]]:
    """
    Tìm vị trí entity_value trong danh sách tokens.
    
    Trả về danh sách (start_idx, end_idx) — end_idx exclusive.
    Sử dụng substring matching linh hoạt cho tiếng Việt.
    """
    if not entity_value or not tokens:
        return []
    
    entity_value = normalize(entity_value).rstrip(".")
    if not entity_value:
        return []
    
    entity_tokens = simple_tokenize(entity_value)
    if not entity_tokens:
        return []
    
    spans = []
    n_ent = len(entity_tokens)
    n_tok = len(tokens)
    
    for i in range(n_tok - n_ent + 1):
        match = True
        for j in range(n_ent):
            t1 = tokens[i + j].lower().rstrip(".,;:")
            t2 = entity_tokens[j].lower().rstrip(".,;:")
            if t1 != t2:
                match = False
                break
        if match:
            spans.append((i, i + n_ent))
    
    return spans


def label_tokens_bio(
    tokens: List[str],
    thuoc_tinh: Dict[str, str],
) -> List[str]:
    """
    Gán nhãn BIO cho danh sách tokens dựa trên thuoc_tinh.
    
    Args:
        tokens: Danh sách tokens đã tokenize
        thuoc_tinh: Dict thuộc tính siêu dữ liệu
    
    Returns:
        Danh sách nhãn BIO, cùng độ dài với tokens
    """
    labels = ["O"] * len(tokens)
    
    # Đánh dấu các vị trí đã gán nhãn (tránh overlap)
    labeled_positions = set()
    
    # Ưu tiên entity dài hơn trước
    entity_items = []
    for field, label_prefix in LABEL_MAP.items():
        value = thuoc_tinh.get(field, "")
        if value:
            entity_items.append((field, label_prefix, value))
    
    # Sort by entity value length descending (entities dài match trước)
    entity_items.sort(key=lambda x: len(x[2]), reverse=True)
    
    for field, label_prefix, value in entity_items:
        spans = find_entity_spans(tokens, value)
        
        for start, end in spans:
            # Kiểm tra không overlap
            span_positions = set(range(start, end))
            if span_positions & labeled_positions:
                continue
            
            # Gán nhãn BIO
            labels[start] = f"B-{label_prefix}"
            for k in range(start + 1, end):
                labels[k] = f"I-{label_prefix}"
            
            labeled_positions.update(span_positions)
            break  # Chỉ lấy match đầu tiên cho mỗi entity
    
    return labels


# =============================================================================
# DATA SOURCES
# =============================================================================

def extract_text_from_docx(docx_path: str) -> Optional[str]:
    """Đọc text từ file .docx sử dụng text_extractor module."""
    try:
        from src.extractors.text_extractor import extract_text
        result = extract_text(docx_path)
        # Ghép phần đầu + phần cuối (nơi chứa metadata)
        parts = []
        if result.get("phan_dau"):
            parts.append(result["phan_dau"])
        if result.get("phan_cuoi"):
            parts.append(result["phan_cuoi"])
        return "\n".join(parts) if parts else None
    except Exception as e:
        print(f"  ⚠️  Lỗi đọc docx {docx_path}: {e}")
        return None


def extract_text_from_txt(txt_path: str) -> Optional[str]:
    """Đọc text từ file .txt."""
    try:
        with open(txt_path, "r", encoding="utf-8") as f:
            return f.read()
    except Exception as e:
        print(f"  ⚠️  Lỗi đọc txt {txt_path}: {e}")
        return None


def synthesize_text_from_json(json_data: Dict) -> str:
    """
    Tạo text giả lập từ JSON metadata.
    Mô phỏng cấu trúc phần đầu + phần cuối của văn bản pháp luật.
    """
    tp = json_data.get("thuoc_tinh", {})
    
    # Phần đầu: Quốc hiệu + thông tin VB
    parts = []
    
    # Header mặc định
    parts.append("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM")
    parts.append("Độc lập - Tự do - Hạnh phúc")
    parts.append("-------")
    
    # Cơ quan ban hành
    co_quan = tp.get("co_quan_ban_hanh", "")
    if co_quan:
        parts.append(co_quan.upper())
    
    # Số ký hiệu
    so_hieu = tp.get("so_ky_hieu", "")
    if so_hieu:
        parts.append(f"Số: {so_hieu}")
    
    # Ngày ban hành
    ngay = tp.get("ngay_ban_hanh", "")
    if ngay:
        # Parse dd/mm/yyyy
        try:
            d, m, y = ngay.split("/")
            parts.append(f"Hà Nội, ngày {d} tháng {m} năm {y}")
        except:
            parts.append(f"Ngày {ngay}")
    
    # Loại văn bản + Tên văn bản
    loai = tp.get("loai_van_ban", "")
    ten = tp.get("ten_van_ban", "")
    if loai:
        parts.append(loai.upper())
    if ten:
        parts.append(ten)
    
    # Căn cứ
    for cc in json_data.get("can_cu", []):
        parts.append(cc)
    
    # Phần cuối: chữ ký
    chuc_danh = tp.get("chuc_danh", "")
    nguoi_ky = tp.get("nguoi_ky", "")
    
    if chuc_danh:
        parts.append(f"KT. {chuc_danh.upper()}" if "KT" not in chuc_danh.upper() else chuc_danh.upper())
    if nguoi_ky:
        parts.append(nguoi_ky)
    
    parts.append("Nơi nhận:")
    parts.append("- Lưu: VT.")
    
    return "\n".join(parts)


# =============================================================================
# SAMPLE GENERATION
# =============================================================================

def create_bio_sample(
    text: str,
    thuoc_tinh: Dict[str, str],
    doc_id: str,
    max_tokens: int = 256,
) -> Optional[Dict]:
    """
    Tạo 1 sample BIO từ text + thuoc_tinh.
    
    Returns:
        Dict với keys: id, tokens, labels, hoặc None nếu không đủ data
    """
    tokens = simple_tokenize(text)
    
    if not tokens:
        return None
    
    # Truncate nếu quá dài
    if len(tokens) > max_tokens:
        tokens = tokens[:max_tokens]
    
    labels = label_tokens_bio(tokens, thuoc_tinh)
    
    # Kiểm tra có ít nhất 1 entity được gán nhãn
    has_entity = any(l != "O" for l in labels)
    if not has_entity:
        return None
    
    # Đếm số entity types đã match
    entity_types = set()
    for l in labels:
        if l.startswith("B-"):
            entity_types.add(l[2:])
    
    return {
        "id": doc_id,
        "tokens": tokens,
        "labels": labels,
        "num_entities": len(entity_types),
    }


# =============================================================================
# MAIN GENERATOR
# =============================================================================

def find_docx_for_id(doc_id: str, docx_dir: str) -> Optional[str]:
    """Tìm file .docx tương ứng với doc_id trong thư mục."""
    for f in os.listdir(docx_dir):
        if f.endswith(".docx") and f.startswith(f"{doc_id}_"):
            return os.path.join(docx_dir, f)
    return None


def find_txt_for_id(doc_id: str, txt_dir: str) -> Optional[str]:
    """Tìm file .txt tương ứng với doc_id."""
    txt_path = os.path.join(txt_dir, f"{doc_id}.txt")
    if os.path.exists(txt_path):
        return txt_path
    return None


def collect_json_files(data_dir: str, limit: int = 0) -> List[Tuple[str, Dict]]:
    """
    Thu thập tất cả file JSON từ data_dir (recursive).
    
    Returns:
        List of (doc_id, json_data)
    """
    results = []
    
    for root, dirs, files in os.walk(data_dir):
        for fname in files:
            if not fname.endswith(".json"):
                continue
            
            fpath = os.path.join(root, fname)
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                doc_id = data.get("_id", Path(fname).stem)
                thuoc_tinh = data.get("thuoc_tinh", {})
                
                # Bỏ qua nếu không có thuoc_tinh
                if not thuoc_tinh or not any(thuoc_tinh.values()):
                    continue
                
                results.append((doc_id, data))
                
            except (json.JSONDecodeError, Exception) as e:
                continue
    
    if limit > 0:
        results = results[:limit]
    
    return results


def generate_dataset(
    data_dir: str,
    docx_dir: str = None,
    txt_dir: str = None,
    output_dir: str = "data/labeled",
    limit: int = 0,
    train_ratio: float = 0.8,
    max_tokens: int = 256,
    verbose: bool = True,
):
    """
    Pipeline chính: tạo dataset BIO-tagged.
    """
    os.makedirs(output_dir, exist_ok=True)
    
    # --- Thu thập JSON ---
    if verbose:
        print(f"📂 Đang quét JSON từ: {data_dir}")
    
    json_items = collect_json_files(data_dir, limit=limit)
    
    if verbose:
        print(f"   Tìm thấy: {len(json_items)} file JSON có thuộc tính")
    
    # --- Tạo samples ---
    samples = []
    stats = {"docx": 0, "txt": 0, "synth": 0, "skipped": 0}
    
    for i, (doc_id, json_data) in enumerate(json_items):
        thuoc_tinh = json_data.get("thuoc_tinh", {})
        text = None
        source = None
        
        # Nguồn 1: File .docx
        if docx_dir and text is None:
            docx_path = find_docx_for_id(doc_id, docx_dir)
            if docx_path:
                text = extract_text_from_docx(docx_path)
                if text:
                    source = "docx"
        
        # Nguồn 2: File .txt
        if txt_dir and text is None:
            txt_path = find_txt_for_id(doc_id, txt_dir)
            if txt_path:
                text = extract_text_from_txt(txt_path)
                if text:
                    source = "txt"
        
        # Nguồn 3: Synthesize từ JSON
        if text is None:
            text = synthesize_text_from_json(json_data)
            source = "synth"
        
        # Tạo sample
        sample = create_bio_sample(text, thuoc_tinh, doc_id, max_tokens=max_tokens)
        
        if sample:
            sample["source"] = source
            samples.append(sample)
            stats[source] += 1
        else:
            stats["skipped"] += 1
        
        if verbose and (i + 1) % 500 == 0:
            print(f"   Đã xử lý: {i + 1}/{len(json_items)}")
    
    if verbose:
        print(f"\n📊 Kết quả tạo sample:")
        print(f"   Từ .docx:     {stats['docx']}")
        print(f"   Từ .txt:      {stats['txt']}")
        print(f"   Synthesized:  {stats['synth']}")
        print(f"   Skipped:      {stats['skipped']}")
        print(f"   Tổng samples: {len(samples)}")
    
    if not samples:
        print("❌ Không tạo được sample nào!")
        return
    
    # --- Shuffle & Split ---
    random.seed(42)
    random.shuffle(samples)
    
    split_idx = int(len(samples) * train_ratio)
    train_data = samples[:split_idx]
    val_data = samples[split_idx:]
    
    # --- Metadata ---
    metadata = {
        "labels": ALL_LABELS,
        "label2id": LABEL2ID,
        "id2label": ID2LABEL,
        "num_labels": len(ALL_LABELS),
        "total_samples": len(samples),
        "train_samples": len(train_data),
        "val_samples": len(val_data),
        "stats": stats,
    }
    
    # --- Export ---
    train_path = os.path.join(output_dir, "train.json")
    val_path = os.path.join(output_dir, "val.json")
    meta_path = os.path.join(output_dir, "metadata.json")
    
    with open(train_path, "w", encoding="utf-8") as f:
        json.dump(train_data, f, ensure_ascii=False, indent=2)
    
    with open(val_path, "w", encoding="utf-8") as f:
        json.dump(val_data, f, ensure_ascii=False, indent=2)
    
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)
    
    if verbose:
        print(f"\n✅ Export hoàn tất:")
        print(f"   Train: {train_path} ({len(train_data)} samples)")
        print(f"   Val:   {val_path} ({len(val_data)} samples)")
        print(f"   Meta:  {meta_path}")
        
        # Hiển thị sample đầu tiên
        if samples:
            s = samples[0]
            print(f"\n📝 Sample mẫu (ID={s['id']}, source={s['source']}):")
            for t, l in zip(s["tokens"][:30], s["labels"][:30]):
                if l != "O":
                    print(f"   {t:30s} → {l}")


# =============================================================================
# CLI
# =============================================================================

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Tạo dataset BIO-tagged cho PhoBERT NER"
    )
    parser.add_argument(
        "--data-dir", "-d",
        required=True,
        help="Thư mục chứa file JSON đã crawl",
    )
    parser.add_argument(
        "--docx-dir",
        default=None,
        help="Thư mục chứa file .docx (tùy chọn)",
    )
    parser.add_argument(
        "--txt-dir",
        default=None,
        help="Thư mục chứa file .txt (tùy chọn)",
    )
    parser.add_argument(
        "--output-dir", "-o",
        default="data/labeled",
        help="Thư mục xuất dataset (mặc định: data/labeled/)",
    )
    parser.add_argument(
        "--limit", "-l",
        type=int,
        default=0,
        help="Giới hạn số JSON file xử lý (0 = tất cả)",
    )
    parser.add_argument(
        "--train-ratio",
        type=float,
        default=0.8,
        help="Tỷ lệ train/val (mặc định: 0.8)",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=256,
        help="Số token tối đa mỗi sample (mặc định: 256)",
    )
    
    args = parser.parse_args()
    
    generate_dataset(
        data_dir=args.data_dir,
        docx_dir=args.docx_dir,
        txt_dir=args.txt_dir,
        output_dir=args.output_dir,
        limit=args.limit,
        train_ratio=args.train_ratio,
        max_tokens=args.max_tokens,
    )
