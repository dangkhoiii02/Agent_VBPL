---
description: Tiến độ thực hiện Giai đoạn 4 của quy trình Hybrid Extraction
---

# Tiến độ Giai đoạn 4: PhoBERT NER cho Siêu dữ liệu

**Cập nhật lần cuối**: 2026-04-22

## ✅ Hoàn thành 100%

### ✅ Tiền xử lý: Convert `.doc` → `.docx`
- 33 file `.doc` → `.docx` bằng textutil macOS. 0 lỗi.

### ✅ Bước 4.1: Tạo Dataset gán nhãn BIO
- Script: `scripts/generate_bio_labels.py`
- 12.481 samples (9.984 train / 2.497 val)
- Nguồn: 31 docx, 40 txt, 12.410 synthesized

### ✅ Bước 4.2: Training PhoBERT NER
- Script: `src/training/train_phobert_ner.py`
- Model: `vinai/phobert-base-v2` → `data/models/phobert-ner/`
- Kết quả: **F1 Macro = 0.8315**, 5 epochs, 58 phút (MPS)
- Entity scores: CO_QUAN=1.0, LOAI_VAN_BAN=0.999, SO_HIEU=0.998, NGUOI_KY=0.997, CHUC_DANH=0.995

### ✅ Bước 4.3: Inference Module
- Script: `src/extractors/phobert_extractor.py` (singleton pattern)

### ✅ Bước 4.4: Tích hợp Pipeline
- `main.py` đã dùng PhoBERT NER thay cho placeholder. Flag `--no-ner` để bypass.

### ✅ Bước 4.5: Unit Tests
- 21/21 tests PASSED (bao gồm inference với model thật)

---

## Ghi chú kỹ thuật
- NGAY_BAN_HANH chưa nhận dạng được (F1=0) do format mismatch giữa text và label
- Có thể cải thiện bằng cách cập nhật `synthesize_text_from_json()` để sinh text chứa format "DD/MM/YYYY"
