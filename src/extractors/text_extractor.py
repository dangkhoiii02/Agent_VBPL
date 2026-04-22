# -*- coding: utf-8 -*-
"""
Text Extractor & Smart Chunking — Đọc file .docx/.doc và cắt văn bản thành 3 phần.

Module này chịu trách nhiệm:
1. Đọc file .docx (header, body, footer) giữ nguyên cấu trúc dòng
2. Tự động convert .doc → .docx bằng textutil (macOS)
3. Chuẩn hóa Unicode (NFC) + xóa khoảng trắng thừa
4. Smart Chunking: cắt văn bản thành Phần Đầu / Phần Thân / Phần Cuối
"""

import os
import re
import tempfile
import unicodedata
from typing import Dict, Optional
from docx import Document


def read_docx(file_path: str) -> str:
    """
    Đọc file .docx, trích xuất text từ header, body, footer.
    Giữ nguyên tuyệt đối các dấu xuống dòng.

    Args:
        file_path: Đường dẫn tới file .docx

    Returns:
        Chuỗi text toàn bộ văn bản
    """
    doc = Document(file_path)
    lines = []

    # 1. Đọc Header (chứa Quốc hiệu, tiêu ngữ, cơ quan ban hành)
    for idx, section in enumerate(doc.sections):
        header = section.header
        if header and (idx == 0 or not header.is_linked_to_previous):
            # Đọc paragraphs trong header
            for para in header.paragraphs:
                text = para.text.strip()
                if text:
                    lines.append(text)

            # Đọc tables trong header (thường chứa Quốc hiệu, số ký hiệu)
            for table in header.tables:
                for row in table.rows:
                    row_data = []
                    for cell in row.cells:
                        cell_text = cell.text.strip()
                        if cell_text and cell_text not in row_data:
                            row_data.append(cell_text)
                    if row_data:
                        lines.append(" | ".join(row_data))

    # 2. Đọc Body (paragraphs + tables xen kẽ, giữ thứ tự gốc)
    # Dùng hybrid: python-docx Paragraph cho text chất lượng,
    # nhưng iterate XML body để phát hiện tables xen kẽ
    body = doc.element.body
    ns = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'

    # Map XML element → python-docx Paragraph object
    para_elements = {p._element: p for p in doc.paragraphs}

    for child in body:
        tag = child.tag
        if tag == f'{ns}p':
            # Paragraph — dùng python-docx text (xử lý runs chính xác)
            para_obj = para_elements.get(child)
            if para_obj:
                text = para_obj.text
                if text and text.strip():
                    lines.append(text)
            else:
                # Fallback nếu element không map được
                text = ''.join(
                    (node.text or '')
                    for node in child.iter(f'{ns}t')
                )
                if text.strip():
                    lines.append(text)
        elif tag == f'{ns}tbl':
            # Table — đọc từng row, gộp cells có nội dung
            tbl_rows = child.findall(f'{ns}tr')
            for row in tbl_rows:
                cells = row.findall(f'{ns}tc')
                row_data = []
                for cell in cells:
                    # Lấy text từng paragraph trong cell, nối bằng newline
                    cell_paras = []
                    for cp in cell.findall(f'{ns}p'):
                        cp_text = ''.join(
                            (node.text or '')
                            for node in cp.iter(f'{ns}t')
                        )
                        if cp_text.strip():
                            cell_paras.append(cp_text.strip())
                    cell_text = '\n'.join(cell_paras).strip()
                    if cell_text and cell_text not in row_data:
                        row_data.append(cell_text)
                if row_data:
                    lines.append(' | '.join(row_data))

    # 3. Đọc Footer (chữ ký, nơi nhận)
    for idx, section in enumerate(doc.sections):
        footer = section.footer
        if footer and (idx == 0 or not footer.is_linked_to_previous):
            for para in footer.paragraphs:
                text = para.text.strip()
                if text:
                    lines.append(text)

    return "\n".join(lines)


def normalize_unicode(text: str) -> str:
    """
    Chuẩn hóa Unicode NFC + xóa khoảng trắng thừa.

    - Chuyển về dạng NFC (dựng sẵn)
    - Thay \xa0 (non-breaking space) thành space thường
    - Xóa khoảng trắng thừa giữa các từ (giữ nguyên \n)
    """
    # Chuẩn hóa NFC
    text = unicodedata.normalize("NFC", text)

    # Thay non-breaking space
    text = text.replace("\xa0", " ")

    # Xóa tab thừa
    text = text.replace("\t", " ")

    # Xóa khoảng trắng thừa trên mỗi dòng (giữ nguyên \n)
    cleaned_lines = []
    for line in text.split("\n"):
        cleaned = re.sub(r"  +", " ", line).strip()
        cleaned_lines.append(cleaned)

    # Xóa các dòng trống liên tiếp (giữ tối đa 1 dòng trống)
    result = []
    prev_empty = False
    for line in cleaned_lines:
        if not line:
            if not prev_empty:
                result.append("")
            prev_empty = True
        else:
            result.append(line)
            prev_empty = False

    return "\n".join(result)


def smart_chunk(text: str) -> Dict[str, str]:
    """
    Cắt văn bản thành 3 phần: Phần Đầu, Phần Thân, Phần Cuối.

    Logic cắt:
    - Phần Đầu: Từ đầu → trước dòng "Chương I/1" hoặc "Điều 1"
    - Phần Thân: Từ "Chương I/1" hoặc "Điều 1" → đến hết điều cuối
    - Phần Cuối: Sau nội dung điều cuối → hết văn bản (chữ ký, nơi nhận)

    Args:
        text: Văn bản đã normalize

    Returns:
        Dict với keys: phan_dau, phan_than, phan_cuoi
    """
    lines = text.split("\n")

    # --- Tìm boundary Đầu/Thân ---
    # "Chương I" hoặc "Chương 1" hoặc "Điều 1."
    BODY_START_PATTERNS = [
        re.compile(r"^Chương\s+(?:I(?![VXI])|1(?!\d))", re.IGNORECASE),
        re.compile(r"^Điều\s+1[\.\:\s]", re.IGNORECASE),
    ]

    body_start_idx = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        for pattern in BODY_START_PATTERNS:
            if pattern.match(stripped):
                body_start_idx = i
                break
        if body_start_idx is not None:
            break

    # --- Tìm boundary Thân/Cuối ---
    # Tìm dòng "Điều" cuối cùng và vùng nội dung của nó
    DIEU_PATTERN = re.compile(r"^Điều\s+\d+", re.IGNORECASE)

    last_dieu_idx = None
    for i, line in enumerate(lines):
        if DIEU_PATTERN.match(line.strip()):
            last_dieu_idx = i

    # Nếu tìm thấy điều cuối, phần cuối bắt đầu sau nội dung của điều đó
    # Heuristic: tìm vùng chữ ký sau điều cuối
    body_end_idx = None
    if last_dieu_idx is not None:
        # Quét từ điều cuối xuống, tìm pattern chữ ký
        SIGNATURE_PATTERNS = [
            re.compile(r"^(?:KT\.\s*)?(?:BỘ TRƯỞNG|THỦ TƯỚNG|CHỦ TỊCH|TỔNG THỐNG)", re.IGNORECASE),
            re.compile(r"^(?:TM\.?|T/M\.?|THAY\s+MẶT)\s*\.?\s*(?:CHÍNH PHỦ|ỦY BAN|HỘI ĐỒNG|QUỐC HỘI|ĐOÀN|BAN)", re.IGNORECASE),
            re.compile(r"^Nơi\s+nhận", re.IGNORECASE),
            re.compile(r"^(?:PHÓ\s+)?(?:THỦ TƯỚNG|BỘ TRƯỞNG|CHỦ TỊCH)", re.IGNORECASE),
            re.compile(r"^(?:THỨ TRƯỞNG|PHÓ THỦ TƯỚNG|PHÓ CHỦ TỊCH)", re.IGNORECASE),
        ]

        for i in range(last_dieu_idx + 1, len(lines)):
            stripped = lines[i].strip()
            for pattern in SIGNATURE_PATTERNS:
                if pattern.match(stripped):
                    body_end_idx = i
                    break
            if body_end_idx is not None:
                break

        # Fallback: quét ngược từ cuối file nếu không tìm thấy
        if body_end_idx is None:
            for i in range(len(lines) - 1, last_dieu_idx, -1):
                stripped = lines[i].strip()
                for pattern in SIGNATURE_PATTERNS:
                    if pattern.match(stripped):
                        body_end_idx = i
                        break
                if body_end_idx is not None:
                    break

    # --- Cắt ---
    if body_start_idx is None:
        # Không tìm thấy Chương/Điều → toàn bộ là phần đầu
        return {
            "phan_dau": text,
            "phan_than": "",
            "phan_cuoi": "",
        }

    phan_dau = "\n".join(lines[:body_start_idx])

    if body_end_idx is not None:
        phan_than = "\n".join(lines[body_start_idx:body_end_idx])
        phan_cuoi = "\n".join(lines[body_end_idx:])
    else:
        phan_than = "\n".join(lines[body_start_idx:])
        phan_cuoi = ""

    return {
        "phan_dau": phan_dau.strip(),
        "phan_than": phan_than.strip(),
        "phan_cuoi": phan_cuoi.strip(),
    }


def extract_text(file_path: str) -> Dict[str, str]:
    """
    Pipeline hoàn chỉnh: đọc .docx → normalize → smart chunk.

    Args:
        file_path: Đường dẫn tới file .docx

    Returns:
        Dict với keys: raw_text, phan_dau, phan_than, phan_cuoi
    """
    raw_text = read_docx(file_path)
    normalized = normalize_unicode(raw_text)
    chunks = smart_chunk(normalized)

    return {
        "raw_text": normalized,
        **chunks,
    }
