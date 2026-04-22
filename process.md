---
description: Tài liệu theo dõi toàn bộ tiến độ dự án AI_VBPL
---

# TỔNG HỢP TIẾN ĐỘ DỰ ÁN AI_VBPL (Đến Giai đoạn 4)

Dự án Hệ thống Trích xuất Thực thể Pháp luật Hybrid (Regex + AI) đang được thực hiện theo đúng kế hoạch. Dưới đây là trạng thái hiện tại của toàn bộ hệ thống.

## 🎯 Mục tiêu Tổng quát
Xử lý dữ liệu từ kho văn bản pháp luật `.doc` / `.docx`, trích xuất thông tin có cấu trúc (Chương, Điều, Khoản, Điểm) và Siêu dữ liệu (Số hiệu, Ngày ban hành, Cơ quan, Người ký...).

---

## 🚀 TRẠNG THÁI CÁC GIAI ĐOẠN

### Giai đoạn 1: Chuẩn bị hạ tầng & Regex cơ bản — [✅ HOÀN THÀNH]
- **Khai phá dữ liệu**: Xây dựng thuật toán gom cụm (Smart Chunking), chia file Word thành `Phần Đầu`, `Phần Thân`, `Phần Cuối`.
- **Text Extractor (`src/extractors/text_extractor.py`)**: Hỗ trợ đọc `.docx`, xử lý table, bold/italic. Đã test chạy rất mượt.

### Giai đoạn 2: Xử lý Phần Thân (Regex State Machine) — [✅ HOÀN THÀNH]
- **Module (`src/extractors/regex_parser.py`)**: Xây dựng máy trạng thái hữu hạn để bóc tách:
  - Danh sách Căn cứ ban hành.
  - Cấu trúc Chương -> Điều -> Khoản -> Điểm.
- Xử lý được các lỗi formatting, xuống dòng sai, hoặc văn bản không có Chương.

### Giai đoạn 3: Lắp ráp Data Model — [✅ HOÀN THÀNH]
- **Module (`src/models/schema.py`)**: Định nghĩa kiến trúc Pydantic mạnh mẽ `VanBanPhapLuat`, `Chuong`, `Dieu`, `ThuocTinh`.
- Lắp ráp xuất ra JSON format chuẩn.

### Giai đoạn 4: NER cho Siêu dữ liệu (PhoBERT + Regex) — [✅ HOÀN THÀNH]
- **Tạo Data tự động (`scripts/generate_bio_labels.py`)**: Sinh ra 12.481 mẫu dữ liệu train từ source JSON crawl được bằng phương pháp gán nhãn BIO tự động.
- **Train AI (`src/training/train_phobert_ner.py`)**: Huấn luyện PhoBERT 5 epochs, đạt **F1 Macro = 0.83**. Nhận dạng cực tốt `Loại Văn Bản`, `Cơ Quan`, `Số Hiệu`, `Người Ký`. Đã fix bug tối ưu tokenizer giúp giảm 5.6 giờ train xuống còn <1 tiếng.
- **Fallback Regex (`src/extractors/regex_metadata.py`)**: Để bù đắp cho những file DOCX bị mất phần Header (PhoBERT không nhìn thấy), tôi đã viết thêm một lớp Regex quét toàn bộ văn bản để tự động fallback các trường bị thiếu (như `Ngày ban hành`, `Tên văn bản`).
- **Logic gộp (Merge)**: Trích xuất = PhoBERT NER + Regex Fallback (Ưu tiên AI, nếu AI trống thì lấy Regex).

---

## 🛠 HIỆN TRẠNG PIPELINE (`main.py`)
Toàn bộ script `main.py` giờ đã là một **End-to-End Pipeline** tự động hoàn toàn:
1. Đọc DOCX.
2. Bóc tách Chương/Điều (Regex).
3. Sử dụng PhoBERT AI tìm Cơ quan, Số hiệu, Người ký, v.v.
4. Bọc lót bằng Regex Fallback tìm Ngày tháng, Tên VB.
5. Xuất `.json`.

*Ví dụ kết quả bạn vừa chạy trên file `176310_NQ 72-2025-UBTVQH...`:*
- Hệ thống phát hiện đây là **Nghị quyết liên tịch** bằng AI.
- Hệ thống móc ra được **Ngày: 27/09/2012** và **Cơ quan: Chính phủ và Đoàn Chủ tịch...** bằng Regex Fallback.
- Mọi dữ liệu đã lưu gọn vào `output_176310.json`.

---

## ⏭ BƯỚC TIẾP THEO (Giai đoạn 5)
1. Chạy Batch Processing nghiệm thu toàn bộ folder `crawled_files/`.
2. Kiểm tra lại một loạt file JSON đầu ra xem có case nào dị thường (edge cases) không để refine Regex.
3. Đóng gói code thành API (nếu bạn cần).
