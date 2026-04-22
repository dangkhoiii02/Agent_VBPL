# -*- coding: utf-8 -*-
"""
PhoBERT NER Extractor — Module inference trích xuất siêu dữ liệu văn bản pháp luật.

Sử dụng model PhoBERT đã fine-tune để predict BIO tags, 
sau đó decode thành ThuocTinh.
"""

import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import torch

from src.models.schema import ThuocTinh


# =============================================================================
# SINGLETON EXTRACTOR
# =============================================================================

class PhoBERTExtractor:
    """
    Singleton PhoBERT NER Extractor.
    
    Load model 1 lần, tái sử dụng cho nhiều document.
    """
    
    _instance = None
    
    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(
        self,
        model_dir: str = "data/models/phobert-ner",
        device: str = None,
    ):
        if self._initialized:
            return
        
        self.model_dir = model_dir
        
        # Auto-detect device
        if device is None:
            if torch.backends.mps.is_available():
                self.device = "mps"
            elif torch.cuda.is_available():
                self.device = "cuda"
            else:
                self.device = "cpu"
        else:
            self.device = device
        
        # Load model & tokenizer
        self._load_model()
        self._initialized = True
    
    def _load_model(self):
        """Load trained model, tokenizer, và label mappings."""
        from transformers import AutoModelForTokenClassification, AutoTokenizer
        
        print(f"🤖 Loading PhoBERT NER model từ {self.model_dir}...")
        
        self.tokenizer = AutoTokenizer.from_pretrained(self.model_dir)
        self.model = AutoModelForTokenClassification.from_pretrained(self.model_dir)
        self.model = self.model.to(self.device)
        self.model.eval()
        
        # Load label mappings
        meta_path = os.path.join(self.model_dir, "training_meta.json")
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        
        self.id2label = {int(k): v for k, v in meta["id2label"].items()}
        self.label2id = {v: int(k) for k, v in meta["id2label"].items()}
        
        print(f"   ✅ Model loaded ({self.device})")
    
    def predict(self, text: str, max_length: int = 256) -> List[Tuple[str, str]]:
        """
        Predict BIO tags cho text.
        
        Tokenize word-by-word giống training NERDataset.
        
        Returns:
            List of (word, label) tuples
        """
        # Normalize & split into words
        text = self._normalize(text)
        words = text.split()
        
        if not words:
            return []
        
        # Tokenize word-by-word (same as training)
        input_ids = [self.tokenizer.cls_token_id]
        word_indices = []  # track which word each subword belongs to
        
        for word_idx, word in enumerate(words):
            word_token_ids = self.tokenizer.encode(word, add_special_tokens=False)
            if not word_token_ids:
                continue
            input_ids.extend(word_token_ids)
            # First subword maps to word, rest are continuation
            word_indices.append(word_idx)
            for _ in range(1, len(word_token_ids)):
                word_indices.append(-1)  # -1 = continuation subword
        
        # Truncate
        if len(input_ids) > max_length - 1:
            input_ids = input_ids[:max_length - 1]
            word_indices = word_indices[:max_length - 2]  # exclude CLS
        
        input_ids.append(self.tokenizer.sep_token_id)
        
        pad_len = max_length - len(input_ids)
        attention_mask = [1] * len(input_ids) + [0] * pad_len
        input_ids = input_ids + [self.tokenizer.pad_token_id] * pad_len
        
        # Predict
        input_tensor = torch.tensor([input_ids], dtype=torch.long).to(self.device)
        mask_tensor = torch.tensor([attention_mask], dtype=torch.long).to(self.device)
        
        with torch.no_grad():
            outputs = self.model(input_ids=input_tensor, attention_mask=mask_tensor)
            predictions = outputs.logits.argmax(dim=-1).squeeze().cpu().tolist()
        
        # Map predictions back to words (take first subword's prediction)
        tokens_with_labels = []
        # Skip CLS token (index 0), iterate through subword predictions
        for sub_idx, word_idx in enumerate(word_indices):
            pred_id = predictions[sub_idx + 1]  # +1 for CLS
            if word_idx >= 0:  # first subword of a word
                label = self.id2label.get(pred_id, "O")
                tokens_with_labels.append((words[word_idx], label))
        
        return tokens_with_labels
    
    def extract_entities(self, text: str) -> Dict[str, str]:
        """
        Extract named entities from text.
        
        Returns:
            Dict mapping entity type → entity value
        """
        token_labels = self.predict(text)
        
        entities = {}
        current_entity = None
        current_tokens = []
        
        for token, label in token_labels:
            if label.startswith("B-"):
                # Save previous entity
                if current_entity and current_tokens:
                    value = self._merge_tokens(current_tokens)
                    if current_entity not in entities:
                        entities[current_entity] = value
                
                current_entity = label[2:]
                current_tokens = [token]
            
            elif label.startswith("I-") and current_entity == label[2:]:
                current_tokens.append(token)
            
            else:
                # Save entity
                if current_entity and current_tokens:
                    value = self._merge_tokens(current_tokens)
                    if current_entity not in entities:
                        entities[current_entity] = value
                
                current_entity = None
                current_tokens = []
        
        # Save last entity
        if current_entity and current_tokens:
            value = self._merge_tokens(current_tokens)
            if current_entity not in entities:
                entities[current_entity] = value
        
        return entities
    
    @staticmethod
    def _normalize(text: str) -> str:
        """Chuẩn hóa text."""
        text = unicodedata.normalize("NFC", text)
        text = text.replace("\xa0", " ").replace("\t", " ")
        text = re.sub(r"\s+", " ", text)
        return text.strip()
    
    @staticmethod
    def _merge_tokens(tokens: List[str]) -> str:
        """Merge subword tokens thành text."""
        text = " ".join(tokens)
        # Fix spacing issues
        text = re.sub(r"\s+", " ", text)
        text = text.strip()
        return text


# =============================================================================
# ENTITY → THUOCTINH MAPPING
# =============================================================================

ENTITY_TO_FIELD = {
    "SO_HIEU": "so_ky_hieu",
    "NGAY_BAN_HANH": "ngay_ban_hanh",
    "LOAI_VAN_BAN": "loai_van_ban",
    "CO_QUAN": "co_quan_ban_hanh",
    "CHUC_DANH": "chuc_danh",
    "NGUOI_KY": "nguoi_ky",
}


def extract_metadata(
    phan_dau: str,
    phan_cuoi: str,
    model_dir: str = "data/models/phobert-ner",
) -> ThuocTinh:
    """
    Trích xuất siêu dữ liệu từ Phần Đầu + Phần Cuối bằng PhoBERT NER.
    
    Args:
        phan_dau: Phần đầu văn bản (Quốc hiệu, số ký hiệu, ngày, ...)
        phan_cuoi: Phần cuối văn bản (chữ ký, chức danh, ...)
        model_dir: Đường dẫn thư mục model
    
    Returns:
        ThuocTinh object đã điền các trường
    """
    extractor = PhoBERTExtractor(model_dir=model_dir)
    
    # Nối phần đầu + phần cuối
    combined_text = f"{phan_dau}\n{phan_cuoi}".strip()
    
    if not combined_text:
        return ThuocTinh()
    
    # Extract entities
    entities = extractor.extract_entities(combined_text)
    
    # Map to ThuocTinh fields
    thuoc_tinh_data = {}
    for entity_type, value in entities.items():
        field_name = ENTITY_TO_FIELD.get(entity_type)
        if field_name:
            thuoc_tinh_data[field_name] = value
    
    return ThuocTinh(**thuoc_tinh_data)


# =============================================================================
# MODEL AVAILABILITY CHECK
# =============================================================================

def is_model_available(model_dir: str = "data/models/phobert-ner") -> bool:
    """Kiểm tra model đã được train và lưu chưa."""
    required_files = [
        "config.json",
        "training_meta.json",
    ]
    return all(
        os.path.exists(os.path.join(model_dir, f))
        for f in required_files
    )


# =============================================================================
# CLI TEST
# =============================================================================

if __name__ == "__main__":
    import sys
    
    model_dir = sys.argv[1] if len(sys.argv) > 1 else "data/models/phobert-ner"
    
    if not is_model_available(model_dir):
        print(f"❌ Model chưa được train! Chạy train_phobert_ner.py trước.")
        sys.exit(1)
    
    # Test với text mẫu
    test_text = """
    CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
    Độc lập - Tự do - Hạnh phúc
    BỘ CÔNG THƯƠNG
    Số: 11/2026/TT-BCT
    Hà Nội, ngày 27 tháng 02 năm 2026
    THÔNG TƯ
    Quy định về truy xuất nguồn gốc thực phẩm
    KT. BỘ TRƯỞNG
    THỨ TRƯỞNG
    Trương Thanh Hoài
    """
    
    print("📝 Test text:")
    print(test_text[:200])
    print(f"\n🔍 Extracting metadata...")
    
    result = extract_metadata(test_text, "", model_dir)
    print(f"\n📦 Kết quả:")
    print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))
