# -*- coding: utf-8 -*-
"""
Main Pipeline — CLI entry point cho hệ thống trích xuất văn bản pháp luật.

Sử dụng:
    python main.py --input file.docx --output result.json
    python main.py --input crawled_files/ --output results/  (batch mode)
"""

import argparse
import json
import os
import sys
import re
from pathlib import Path

# Thêm project root vào path
sys.path.insert(0, str(Path(__file__).parent))

from src.extractors.text_extractor import extract_text
from src.extractors.regex_parser import (
    extract_chuong_dieu, extract_can_cu, normalize_text_for_parsing
)
from src.extractors.phobert_extractor import extract_metadata, is_model_available
from src.extractors.regex_metadata import extract_metadata_regex, merge_metadata
from src.assembler import merge_results, export_json
from src.models.schema import ThuocTinh


def extract_id_from_filename(filename: str) -> str:
    """Trích xuất ID từ tên file (VD: 176310_NQ... → 176310)."""
    match = re.match(r"^(\d+)", os.path.basename(filename))
    if match:
        return match.group(1)
    return os.path.splitext(os.path.basename(filename))[0]


def process_document(
    docx_path: str,
    doc_id: str = None,
    output_path: str = None,
    verbose: bool = True,
    use_ner: bool = True,
) -> str:
    """
    Pipeline xử lý 1 văn bản .docx.

    Luồng:
    1. Đọc & cắt khối (Smart Chunking)
    2. Regex: Chương/Điều (Phần Thân) + Căn cứ (Phần Đầu)
    3. [TODO] PhoBERT: Metadata (Phần Đầu + Cuối) — hiện dùng placeholder
    4. Lắp ráp & xuất JSON

    Args:
        docx_path: Đường dẫn tới file .docx
        doc_id: ID (mặc định: trích từ tên file)
        output_path: Đường dẫn file JSON output
        verbose: In thông tin chi tiết

    Returns:
        Đường dẫn file JSON đã xuất
    """
    if doc_id is None:
        doc_id = extract_id_from_filename(docx_path)

    if output_path is None:
        output_path = f"output_{doc_id}.json"

    if verbose:
        print(f"\n{'='*60}")
        print(f"📄 Xử lý: {os.path.basename(docx_path)}")
        print(f"   ID: {doc_id}")
        print(f"{'='*60}")

    # --- Bước 1: Đọc & Cắt khối ---
    if verbose:
        print(f"\n📖 Bước 1: Đọc file và Smart Chunking...")

    result = extract_text(docx_path)

    if verbose:
        print(f"   Phần Đầu: {len(result['phan_dau'])} chars")
        print(f"   Phần Thân: {len(result['phan_than'])} chars")
        print(f"   Phần Cuối: {len(result['phan_cuoi'])} chars")

    # --- Bước 2: Normalize text ---
    phan_dau = normalize_text_for_parsing(result["phan_dau"])
    phan_than = normalize_text_for_parsing(result["phan_than"])
    phan_cuoi = normalize_text_for_parsing(result["phan_cuoi"])

    # --- Bước 3: Regex — Chương/Điều + Căn cứ ---
    if verbose:
        print(f"\n🔍 Bước 2: Regex State Machine...")

    chuong_list = extract_chuong_dieu(phan_than)
    can_cu = extract_can_cu(phan_dau)

    total_dieu = sum(len(ch.dieu) for ch in chuong_list)

    if verbose:
        print(f"   Chương: {len(chuong_list)}")
        print(f"   Điều:   {total_dieu}")
        print(f"   Căn cứ: {len(can_cu)}")

    # --- Bước 4: PhoBERT NER ---
    if use_ner and is_model_available():
        if verbose:
            print(f"\n🤖 Bước 3a: PhoBERT NER Metadata Extraction...")
        try:
            thuoc_tinh_ner = extract_metadata(phan_dau, phan_cuoi)
            if verbose:
                print(f"   [NER] Số ký hiệu:  {thuoc_tinh_ner.so_ky_hieu or '(trống)'}")
                print(f"   [NER] Cơ quan BH:   {thuoc_tinh_ner.co_quan_ban_hanh or '(trống)'}")
                print(f"   [NER] Loại VB:      {thuoc_tinh_ner.loai_van_ban or '(trống)'}")
                print(f"   [NER] Người ký:     {thuoc_tinh_ner.nguoi_ky or '(trống)'}")
        except Exception as e:
            if verbose:
                print(f"   ⚠️  PhoBERT NER lỗi: {e}")
            thuoc_tinh_ner = ThuocTinh()
    else:
        thuoc_tinh_ner = ThuocTinh()

    # --- Bước 4b: Regex Fallback ---
    if verbose:
        print(f"\n🔧 Bước 3b: Regex Fallback Metadata...")
    
    raw_text = result.get("raw_text", f"{phan_dau}\n{phan_than}\n{phan_cuoi}")
    thuoc_tinh_regex = extract_metadata_regex(raw_text)
    
    if verbose:
        print(f"   [Regex] Số ký hiệu:  {thuoc_tinh_regex.so_ky_hieu or '(trống)'}")
        print(f"   [Regex] Ngày BH:     {thuoc_tinh_regex.ngay_ban_hanh or '(trống)'}")
        print(f"   [Regex] Cơ quan BH:  {thuoc_tinh_regex.co_quan_ban_hanh or '(trống)'}")
        print(f"   [Regex] Tên VB:      {(thuoc_tinh_regex.ten_van_ban or '(trống)')[:60]}")
    
    # Merge: NER > Regex > Trống
    thuoc_tinh = merge_metadata(thuoc_tinh_ner, thuoc_tinh_regex)
    
    if verbose:
        print(f"\n   📋 Kết quả merge:")
        print(f"   Số ký hiệu:      {thuoc_tinh.so_ky_hieu or '(trống)'}")
        print(f"   Ngày ban hành:    {thuoc_tinh.ngay_ban_hanh or '(trống)'}")
        print(f"   Loại VB:          {thuoc_tinh.loai_van_ban or '(trống)'}")
        print(f"   Cơ quan BH:       {thuoc_tinh.co_quan_ban_hanh or '(trống)'}")
        print(f"   Tên VB:           {(thuoc_tinh.ten_van_ban or '(trống)')[:60]}")
        print(f"   Người ký:         {thuoc_tinh.nguoi_ky or '(trống)'}")

    # --- Bước 5: Lắp ráp & Xuất ---
    if verbose:
        print(f"\n📦 Bước 4: Lắp ráp & Xuất JSON...")

    van_ban = merge_results(
        doc_id=doc_id,
        thuoc_tinh=thuoc_tinh,
        can_cu=can_cu,
        chuong_list=chuong_list,
    )

    output_file = export_json(van_ban, output_path)

    if verbose:
        print(f"   ✅ Đã xuất: {output_file}")
        print(f"\n{'='*60}")
        print(f"📊 TỔNG KẾT")
        print(f"   ID:      {doc_id}")
        print(f"   Chương:  {len(chuong_list)}")
        print(f"   Điều:    {total_dieu}")
        print(f"   Căn cứ:  {len(can_cu)}")
        print(f"   Output:  {output_file}")
        print(f"{'='*60}")

    return output_file


def main():
    parser = argparse.ArgumentParser(
        description="Hệ thống trích xuất thực thể văn bản pháp luật (Hybrid PhoBERT + Regex)"
    )
    parser.add_argument(
        "--input", "-i",
        required=True,
        help="Đường dẫn file .docx hoặc thư mục chứa nhiều file .docx"
    )
    parser.add_argument(
        "--output", "-o",
        default=None,
        help="Đường dẫn file/thư mục output JSON (mặc định: output_<ID>.json)"
    )
    parser.add_argument(
        "--id",
        default=None,
        help="ID văn bản (mặc định: trích từ tên file)"
    )
    parser.add_argument(
        "--quiet", "-q",
        action="store_true",
        help="Tắt output chi tiết"
    )
    parser.add_argument(
        "--no-ner",
        action="store_true",
        help="Bỏ qua PhoBERT NER (dùng ThuocTinh rỗng)"
    )

    args = parser.parse_args()
    input_path = args.input

    # --- Single file mode ---
    if os.path.isfile(input_path):
        if not input_path.endswith(".docx"):
            print(f"❌ File không phải .docx: {input_path}")
            sys.exit(1)

        output = args.output
        if output and os.path.isdir(output):
            doc_id = args.id or extract_id_from_filename(input_path)
            output = os.path.join(output, f"output_{doc_id}.json")

        process_document(
            docx_path=input_path,
            doc_id=args.id,
            output_path=output,
            verbose=not args.quiet,
            use_ner=not args.no_ner,
        )

    # --- Batch mode (thư mục) ---
    elif os.path.isdir(input_path):
        docx_files = sorted([
            f for f in os.listdir(input_path)
            if f.endswith(".docx")
        ])

        if not docx_files:
            print(f"❌ Không tìm thấy file .docx trong: {input_path}")
            sys.exit(1)

        # Tạo thư mục output nếu cần
        output_dir = args.output or "results"
        os.makedirs(output_dir, exist_ok=True)

        print(f"📂 Batch mode: {len(docx_files)} file .docx")
        print(f"📁 Output dir: {output_dir}\n")

        success = 0
        failed = 0

        for docx_file in docx_files:
            try:
                docx_path = os.path.join(input_path, docx_file)
                doc_id = extract_id_from_filename(docx_file)
                output_path = os.path.join(output_dir, f"output_{doc_id}.json")

                process_document(
                    docx_path=docx_path,
                    doc_id=doc_id,
                    output_path=output_path,
                    verbose=not args.quiet,
                    use_ner=not args.no_ner,
                )
                success += 1
            except Exception as e:
                print(f"❌ Lỗi xử lý {docx_file}: {e}")
                failed += 1

        print(f"\n{'='*60}")
        print(f"📊 KẾT QUẢ BATCH")
        print(f"   Thành công:  {success}")
        print(f"   Thất bại:    {failed}")
        print(f"   Output dir:  {output_dir}")
        print(f"{'='*60}")

    else:
        print(f"❌ Không tìm thấy: {input_path}")
        sys.exit(1)


if __name__ == "__main__":
    main()
