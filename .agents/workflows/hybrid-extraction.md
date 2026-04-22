---
description: Workflow xây dựng hệ thống trích xuất thực thể văn bản pháp luật bằng Kiến trúc Hybrid (PhoBERT + Regex State Machine)
---

# Workflow: Hybrid Legal Document Entity Extraction

## Tổng quan Kiến trúc

```
┌──────────────────┐
│   File .docx     │
└───────┬──────────┘
        │
        ▼
┌──────────────────────────────┐
│  Module 1: Tiền xử lý       │
│  (text_extractor.py)         │
│  - Đọc .docx/.doc            │
│  - Chuẩn hóa Unicode         │
│  - Cắt 3 phần: Đầu/Thân/Cuối│
└──────────┬───────────────────┘
           │
     ┌─────┴─────────────────┐
     │                       │
     ▼                       ▼
┌─────────────────┐  ┌──────────────────────┐
│ Module 3: NER   │  │ Module 4: Regex FSM  │
│ (PhoBERT)       │  │ (regex_parser.py)    │
│ Phần Đầu+Cuối  │  │ Phần Thân            │
│ → ThuocTinh     │  │ → Chương[], Điều[]   │
│   + CanCu       │  │   + CanCu            │
└───────┬─────────┘  └──────────┬───────────┘
        │                       │
        ▼                       ▼
     ┌──────────────────────────┐
     │ Module 5: Assembly       │
     │ (assembler.py)           │
     │ - Merge ThuocTinh+Chuong │
     │ - Validate Pydantic      │
     │ - Export JSON             │
     └──────────────────────────┘
```

---

## Giai đoạn 1: Khởi tạo Kiến trúc & Schema

### Bước 1.1: Thiết lập môi trường
// turbo
```bash
cd /Users/dangkhoii/AI_VBPL && python3 -m venv .venv && source .venv/bin/activate
```

### Bước 1.2: Cài đặt dependencies
```bash
cd /Users/dangkhoii/AI_VBPL && source .venv/bin/activate && pip install transformers torch pydantic python-docx pyvi underthesea
```

### Bước 1.3: Tạo cấu trúc thư mục
// turbo
```bash
cd /Users/dangkhoii/AI_VBPL && mkdir -p src/{models,extractors,training} data/{raw_docx,labeled,models} scripts tests
```

### Bước 1.4: Định nghĩa Pydantic Models
Tạo file `src/models/schema.py` với các class:
- `ThuocTinh`: so_ky_hieu, ngay_ban_hanh, loai_van_ban, ngay_co_hieu_luc, co_quan_ban_hanh, chuc_danh, nguoi_ky, pham_vi, ten_van_ban, tinh_trang_hieu_luc, nguon_thu_thap
- `Dieu`: so_dieu, ten_dieu
- `Chuong`: so_chuong, ten_chuong, dieu: List[Dieu]
- `MetadataHeThong`: ngay_crawl, source_url, doc_url, pdf_url
- `VanBanPhapLuat`: _id, thuoc_tinh, van_ban_lien_quan, can_cu, chuong, metadata_he_thong

---

## Giai đoạn 2: Tiền xử lý & Phân rã dữ liệu (Smart Chunking)

### Bước 2.1: Viết Text Extractor
Tạo file `src/extractors/text_extractor.py`:
- Hàm `read_docx(file_path)`: Đọc .docx giữ nguyên cấu trúc dòng, header, footer
- Hàm `normalize_unicode(text)`: NFC normalization, xóa khoảng trắng thừa
- Hàm `smart_chunk(text)` → trả về dict `{phan_dau, phan_than, phan_cuoi}`

### Bước 2.2: Logic cắt khối
Tiêu chí cắt:
- **Phần Đầu**: Từ đầu → trước dòng "Chương I" hoặc "Điều 1"
- **Phần Cuối**: Từ sau dòng cuối cùng có "Điều" → hết văn bản (chữ ký, nơi nhận)
- **Phần Thân**: Phần còn lại giữa Đầu và Cuối

### Bước 2.3: Kiểm tra
```bash
cd /Users/dangkhoii/AI_VBPL && python -m pytest tests/test_text_extractor.py -v
```

---

## Giai đoạn 3: Trích xuất Cấu trúc bằng Regex State Machine

> **Lưu ý**: Giai đoạn này được thực hiện TRƯỚC Giai đoạn PhoBERT vì không cần huấn luyện, có thể kiểm tra ngay.

### Bước 3.1: Viết Regex Parser
Tạo file `src/extractors/regex_parser.py`:
- Định nghĩa regex patterns: `CHUONG_PATTERN`, `DIEU_PATTERN`, `CAN_CU_PATTERN`
- Hàm `extract_chuong_dieu(phan_than)` → List[Chuong]
- Hàm `extract_can_cu(phan_dau)` → List[str]

### Bước 3.2: Logic State Machine
```python
state = "INIT"
for line in phan_than.split('\n'):
    if match_chuong(line):
        state = "IN_CHUONG"
        create_new_chuong()
    elif match_dieu(line):
        state = "IN_DIEU"
        create_new_dieu()
    else:
        append_to_current_dieu()
```

### Bước 3.3: Kiểm tra
```bash
cd /Users/dangkhoii/AI_VBPL && python -m pytest tests/test_regex_parser.py -v
```

---

## Giai đoạn 4: PhoBERT NER cho Siêu dữ liệu

### Bước 4.1: Tạo Dataset gán nhãn BIO
Tạo file `scripts/generate_bio_labels.py`:
- Đọc các file JSON đã crawl (từ `vbpl-data-crawler/data/`)
- Tự động gán nhãn BIO dựa trên mapping:
  - `B-SO_HIEU`, `I-SO_HIEU`
  - `B-NGAY_BAN_HANH`, `I-NGAY_BAN_HANH`
  - `B-LOAI_VAN_BAN`, `I-LOAI_VAN_BAN`
  - `B-CO_QUAN`, `I-CO_QUAN`
  - `B-CHUC_DANH`, `I-CHUC_DANH`
  - `B-NGUOI_KY`, `I-NGUOI_KY`
  - `O` (Outside)
- Xuất file `data/labeled/train.json`, `data/labeled/val.json`

### Bước 4.2: Viết Training Script
Tạo file `src/training/train_phobert_ner.py`:
- Load `vinai/phobert-base-v2`
- Custom Dataset class cho BIO tagging
- Training loop với early stopping
- Lưu model tốt nhất vào `data/models/phobert-ner/`

### Bước 4.3: Huấn luyện
```bash
cd /Users/dangkhoii/AI_VBPL && source .venv/bin/activate && python src/training/train_phobert_ner.py
```

### Bước 4.4: Viết Inference Module
Tạo file `src/extractors/phobert_extractor.py`:
- Hàm `extract_metadata(phan_dau, phan_cuoi)` → ThuocTinh
- Bao gồm: word segmentation (pyvi) → tokenize → predict → BIO decode → map to ThuocTinh

### Bước 4.5: Kiểm tra
```bash
cd /Users/dangkhoii/AI_VBPL && python -m pytest tests/test_phobert_extractor.py -v
```

---

## Giai đoạn 5: Lắp ráp & Kết xuất

### Bước 5.1: Viết Assembler
Tạo file `src/assembler.py`:
- Hàm `merge_results(thuoc_tinh, can_cu, chuong_list, metadata)` → VanBanPhapLuat
- Pydantic validation tự động
- Export JSON với `ensure_ascii=False`

### Bước 5.2: Viết Pipeline chính
Tạo file `main.py`:
```python
def process_document(docx_path: str, doc_id: str) -> str:
    # 1. Đọc & cắt khối
    text = read_docx(docx_path)
    chunks = smart_chunk(text)
    
    # 2. Regex: Chương/Điều (Phần Thân)
    chuong_list = extract_chuong_dieu(chunks['phan_than'])
    can_cu = extract_can_cu(chunks['phan_dau'])
    
    # 3. PhoBERT: Metadata (Phần Đầu + Cuối)
    thuoc_tinh = extract_metadata(chunks['phan_dau'], chunks['phan_cuoi'])
    
    # 4. Lắp ráp & xuất JSON
    result = merge_results(thuoc_tinh, can_cu, chuong_list)
    return export_json(result)
```

### Bước 5.3: Chạy thử
```bash
cd /Users/dangkhoii/AI_VBPL && source .venv/bin/activate && python main.py --input crawled_files/176310_NQ*.docx --output results/
```

### Bước 5.4: So sánh với output_data.json
```bash
cd /Users/dangkhoii/AI_VBPL && python scripts/compare_output.py --expected output_data.json --actual results/187166.json
```

---

## Thứ tự thực hiện khuyến nghị

1. **Giai đoạn 1** → Schema & Môi trường (cơ sở hạ tầng)
2. **Giai đoạn 2** → Text Extractor (đầu vào cho mọi thứ)
3. **Giai đoạn 3** → Regex Parser (kiểm tra được ngay, không cần train)
4. **Giai đoạn 4** → PhoBERT NER (cần thời gian train)
5. **Giai đoạn 5** → Assembly & Export (ghép nối cuối cùng)
