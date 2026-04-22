# -*- coding: utf-8 -*-
"""
Tests cho PhoBERT NER Extractor.

Kiểm tra:
1. BIO label generation
2. Inference (nếu model đã train)
3. Edge cases
"""

import json
import os
import sys
import pytest
from pathlib import Path

# Thêm project root vào path
PROJECT_ROOT = str(Path(__file__).parent.parent)
sys.path.insert(0, PROJECT_ROOT)

from scripts.generate_bio_labels import (
    simple_tokenize,
    find_entity_spans,
    label_tokens_bio,
    create_bio_sample,
    synthesize_text_from_json,
    ALL_LABELS,
    LABEL2ID,
)
from src.models.schema import ThuocTinh


# =============================================================================
# TEST: TOKENIZER
# =============================================================================

class TestSimpleTokenize:
    def test_basic(self):
        tokens = simple_tokenize("Số: 11/2026/TT-BCT")
        assert "Số" in tokens
        assert ":" in tokens
        assert "11/2026/TT-BCT" in tokens

    def test_vietnamese(self):
        tokens = simple_tokenize("Bộ Công Thương ban hành")
        assert tokens == ["Bộ", "Công", "Thương", "ban", "hành"]

    def test_empty(self):
        assert simple_tokenize("") == []
        assert simple_tokenize("   ") == []

    def test_punctuation(self):
        tokens = simple_tokenize("Hà Nội, ngày 27 tháng 02 năm 2026")
        assert "," in tokens
        assert "27" in tokens


# =============================================================================
# TEST: ENTITY SPAN DETECTION
# =============================================================================

class TestFindEntitySpans:
    def test_single_word(self):
        tokens = ["Bộ", "Công", "Thương"]
        spans = find_entity_spans(tokens, "Bộ Công Thương")
        assert len(spans) == 1
        assert spans[0] == (0, 3)

    def test_number(self):
        tokens = ["Số", ":", "11/2026/TT-BCT"]
        spans = find_entity_spans(tokens, "11/2026/TT-BCT")
        assert len(spans) == 1
        assert spans[0] == (2, 3)

    def test_date(self):
        tokens = ["ngày", "27", "tháng", "02", "năm", "2026"]
        spans = find_entity_spans(tokens, "27")
        assert len(spans) >= 1

    def test_not_found(self):
        tokens = ["Bộ", "Công", "Thương"]
        spans = find_entity_spans(tokens, "Bộ Y Tế")
        assert len(spans) == 0

    def test_empty(self):
        assert find_entity_spans([], "test") == []
        assert find_entity_spans(["a"], "") == []
        assert find_entity_spans(["a"], "   ") == []


# =============================================================================
# TEST: BIO LABELING
# =============================================================================

class TestLabelTokensBIO:
    def test_basic_labeling(self):
        tokens = ["Số", ":", "11/2026/TT-BCT", "ban", "hành"]
        thuoc_tinh = {"so_ky_hieu": "11/2026/TT-BCT"}
        
        labels = label_tokens_bio(tokens, thuoc_tinh)
        
        assert len(labels) == len(tokens)
        assert labels[2] == "B-SO_HIEU"

    def test_multi_word_entity(self):
        tokens = ["BỘ", "CÔNG", "THƯƠNG", "ban", "hành"]
        thuoc_tinh = {"co_quan_ban_hanh": "BỘ CÔNG THƯƠNG"}
        
        labels = label_tokens_bio(tokens, thuoc_tinh)
        
        assert labels[0] == "B-CO_QUAN"
        assert labels[1] == "I-CO_QUAN"
        assert labels[2] == "I-CO_QUAN"
        assert labels[3] == "O"

    def test_multiple_entities(self):
        tokens = ["Số", ":", "11/2026/TT-BCT", "của", "Bộ", "Công", "Thương"]
        thuoc_tinh = {
            "so_ky_hieu": "11/2026/TT-BCT",
            "co_quan_ban_hanh": "Bộ Công Thương",
        }
        
        labels = label_tokens_bio(tokens, thuoc_tinh)
        
        assert labels[2] == "B-SO_HIEU"
        assert labels[4] == "B-CO_QUAN"
        assert labels[5] == "I-CO_QUAN"
        assert labels[6] == "I-CO_QUAN"

    def test_no_match(self):
        tokens = ["abc", "def"]
        thuoc_tinh = {"so_ky_hieu": "xyz"}
        
        labels = label_tokens_bio(tokens, thuoc_tinh)
        
        assert all(l == "O" for l in labels)

    def test_all_label_types(self):
        """Verify all defined labels are valid."""
        assert "O" in ALL_LABELS
        assert "B-SO_HIEU" in ALL_LABELS
        assert "I-SO_HIEU" in ALL_LABELS
        assert "B-NGUOI_KY" in ALL_LABELS
        assert len(LABEL2ID) == len(ALL_LABELS)


# =============================================================================
# TEST: SAMPLE CREATION
# =============================================================================

class TestCreateBIOSample:
    def test_basic_sample(self):
        text = "Số: 11/2026/TT-BCT của Bộ Công Thương"
        thuoc_tinh = {
            "so_ky_hieu": "11/2026/TT-BCT",
            "co_quan_ban_hanh": "Bộ Công Thương",
        }
        
        sample = create_bio_sample(text, thuoc_tinh, "test_001")
        
        assert sample is not None
        assert sample["id"] == "test_001"
        assert len(sample["tokens"]) == len(sample["labels"])
        assert sample["num_entities"] >= 1

    def test_no_entity_match(self):
        text = "Đây là văn bản test"
        thuoc_tinh = {"so_ky_hieu": "999/2099/XXXX"}
        
        sample = create_bio_sample(text, thuoc_tinh, "test_002")
        
        # Should return None because no entity matched
        assert sample is None

    def test_max_tokens(self):
        text = " ".join(["token"] * 500)
        thuoc_tinh = {"loai_van_ban": "token"}
        
        sample = create_bio_sample(text, thuoc_tinh, "test_003", max_tokens=100)
        
        assert sample is not None
        assert len(sample["tokens"]) <= 100


# =============================================================================
# TEST: TEXT SYNTHESIS
# =============================================================================

class TestSynthesizeText:
    def test_basic_synthesis(self):
        json_data = {
            "thuoc_tinh": {
                "so_ky_hieu": "11/2026/TT-BCT",
                "ngay_ban_hanh": "27/02/2026",
                "loai_van_ban": "Thông tư",
                "co_quan_ban_hanh": "Bộ Công Thương",
                "chuc_danh": "Thứ trưởng",
                "nguoi_ky": "Trương Thanh Hoài",
            },
            "can_cu": ["Căn cứ Luật Test"],
        }
        
        text = synthesize_text_from_json(json_data)
        
        assert "11/2026/TT-BCT" in text
        assert "BỘ CÔNG THƯƠNG" in text.upper()
        assert "Trương Thanh Hoài" in text
        assert "THÔNG TƯ" in text

    def test_empty_json(self):
        text = synthesize_text_from_json({"thuoc_tinh": {}})
        # Should still produce some default text
        assert "CỘNG HÒA" in text


# =============================================================================
# TEST: PHOBERT EXTRACTOR (chỉ chạy nếu model đã train)
# =============================================================================

class TestPhoBERTExtractor:
    @pytest.fixture
    def model_dir(self):
        return "data/models/phobert-ner"

    def test_model_availability_check(self):
        from src.extractors.phobert_extractor import is_model_available
        # Chỉ kiểm tra function chạy được
        result = is_model_available("nonexistent_path")
        assert result is False

    @pytest.mark.skipif(
        not os.path.exists("data/models/phobert-ner/config.json"),
        reason="Model chưa được train"
    )
    def test_extract_metadata(self, model_dir):
        from src.extractors.phobert_extractor import extract_metadata
        
        phan_dau = """
        CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
        BỘ CÔNG THƯƠNG
        Số: 11/2026/TT-BCT
        Hà Nội, ngày 27 tháng 02 năm 2026
        THÔNG TƯ
        """
        phan_cuoi = """
        KT. BỘ TRƯỞNG
        THỨ TRƯỞNG
        Trương Thanh Hoài
        """
        
        result = extract_metadata(phan_dau, phan_cuoi, model_dir)
        
        assert isinstance(result, ThuocTinh)
        # Model should extract at least something
        assert result.so_ky_hieu or result.co_quan_ban_hanh


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
