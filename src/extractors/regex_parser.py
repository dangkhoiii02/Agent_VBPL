# -*- coding: utf-8 -*-
"""
Regex State Machine Parser — Bóc tách cấu trúc Chương/Điều từ Phần Thân
và Căn cứ pháp lý từ Phần Đầu.

Module này không cần AI, chỉ dùng biểu thức chính quy + máy trạng thái.
"""

import re
from typing import List, Optional
from src.models.schema import Dieu, Chuong


# =============================================================================
# REGEX PATTERNS
# =============================================================================

# Số La Mã (I → XXXIX)
_ROMAN = r"(?:X{0,3}(?:IX|IV|V?I{0,3}))"
# Số Chương: La Mã hoặc Ả Rập
_NUM_CHUONG = rf"(?:{_ROMAN}|[0-9]+[a-z]?)"

# Pattern bắt dòng "Chương X" hoặc "CHƯƠNG X"
CHUONG_PATTERN = re.compile(
    rf"^(?:CHƯƠNG|Chương)\s+({_NUM_CHUONG})\s*[\.\:\-]?\s*(.*)$",
    re.IGNORECASE
)

# Pattern bắt dòng "Điều X. Tiêu đề" hoặc "Điều X:"
DIEU_PATTERN = re.compile(
    r"^Điều\s+(\d+[a-z]?)\s*[\.\:\-]?\s*(.*)",
    re.IGNORECASE
)

# Pattern bắt dòng "Căn cứ ..."
CAN_CU_PATTERN = re.compile(
    r"^Căn\s+cứ\b",
    re.IGNORECASE
)

# Pattern "Theo đề nghị..." hoặc "Bộ trưởng Bộ ... ban hành..."
PHAN_CUOI_CAN_CU_PATTERN = re.compile(
    r"^(?:Theo\s+đề\s+nghị|(?:Bộ\s+trưởng|Chủ\s+tịch|Thủ\s+tướng).*ban\s+hành)",
    re.IGNORECASE
)

# Pattern cho dòng tiêu đề chương (thường IN HOA)
TITLE_PATTERN = re.compile(r"^[A-ZÀ-Ỹ\s,\-()]+$")

# Patterns đánh dấu bắt đầu phần thân (dừng thu thập căn cứ)
BODY_START_PATTERN = re.compile(
    r"^(?:Chương|CHƯƠNG)\s+",
    re.IGNORECASE
)

# Patterns dừng thu thập căn cứ (lệnh ban hành, quyết nghị)
STOP_CAN_CU_PATTERN = re.compile(
    r"^(?:QUYẾT\s+NGHỊ|QUYẾT\s+ĐỊNH\s*:|BAN\s+HÀNH)\s*$",
    re.IGNORECASE
)


# =============================================================================
# CĂN CỨ EXTRACTOR
# =============================================================================

def extract_can_cu(phan_dau: str) -> List[str]:
    """
    Trích xuất danh sách căn cứ pháp lý từ Phần Đầu.

    Logic:
    - Bắt các dòng bắt đầu bằng "Căn cứ"
    - Nối dòng tiếp nếu chưa kết thúc bằng ";"
    - Thu thập cả dòng "Theo đề nghị..." và "Bộ trưởng ... ban hành..."

    Args:
        phan_dau: Phần đầu văn bản (trước Chương I / Điều 1)

    Returns:
        Danh sách các căn cứ pháp lý (đã làm sạch)
    """
    lines = phan_dau.split("\n")
    can_cu_list = []
    current_can_cu = None

    for line in lines:
        stripped = line.strip()

        # Bỏ qua dòng trống
        if not stripped:
            if current_can_cu:
                can_cu_list.append(_clean_can_cu(current_can_cu))
                current_can_cu = None
            continue

        # Dừng nếu gặp "Chương" hoặc "Điều" → đã vào phần thân
        if BODY_START_PATTERN.match(stripped) or re.match(r"^Điều\s+\d+", stripped):
            if current_can_cu:
                can_cu_list.append(_clean_can_cu(current_can_cu))
                current_can_cu = None
            break

        # Dừng nếu gặp "QUYẾT NGHỊ", "BAN HÀNH" (standalone)
        if STOP_CAN_CU_PATTERN.match(stripped):
            if current_can_cu:
                can_cu_list.append(_clean_can_cu(current_can_cu))
                current_can_cu = None
            break

        # Dòng bắt đầu bằng "Căn cứ"
        if CAN_CU_PATTERN.match(stripped):
            # Lưu căn cứ trước đó (nếu có)
            if current_can_cu:
                can_cu_list.append(_clean_can_cu(current_can_cu))
            current_can_cu = stripped

        # Dòng "Theo đề nghị..." hoặc "Bộ trưởng ... ban hành..."
        elif PHAN_CUOI_CAN_CU_PATTERN.match(stripped):
            if current_can_cu:
                can_cu_list.append(_clean_can_cu(current_can_cu))
            current_can_cu = stripped

        # Nối tiếp dòng nếu đang trong căn cứ
        elif current_can_cu:
            current_can_cu += " " + stripped

            # Kết thúc nếu dòng đó có ";"
            if stripped.rstrip().endswith(";"):
                can_cu_list.append(_clean_can_cu(current_can_cu))
                current_can_cu = None

    # Thêm căn cứ cuối
    if current_can_cu:
        can_cu_list.append(_clean_can_cu(current_can_cu))

    return [c for c in can_cu_list if c and len(c) > 5]


def _clean_can_cu(text: str) -> str:
    """Làm sạch 1 căn cứ: xóa dấu ; thừa, khoảng trắng thừa, trailing command."""
    text = re.sub(r"\s+", " ", text).strip()
    text = text.rstrip(";").strip()
    # Loại bỏ trailing command words (QUYẾT NGHỊ, BAN HÀNH, etc.)
    text = re.sub(
        r"[,;]?\s*(?:QUYẾT\s+NGHỊ|QUYẾT\s+ĐỊNH|BAN\s+HÀNH)\s*$",
        "", text, flags=re.IGNORECASE
    ).strip().rstrip(",.;")
    return text


# =============================================================================
# CHƯƠNG / ĐIỀU EXTRACTOR (STATE MACHINE)
# =============================================================================

def extract_chuong_dieu(phan_than: str) -> List[Chuong]:
    """
    Bóc tách cấu trúc phân cấp Chương → Điều bằng State Machine.

    Quét từng dòng từ trên xuống:
    - Gặp "Chương X" → tạo Chuong mới
    - Gặp "Điều X. Tiêu đề" → tạo Dieu mới, gán vào Chương hiện tại
    - Không match → bỏ qua (nội dung điều, không cần lưu)

    Nếu văn bản không có chương, các điều sẽ được đặt vào chương "ẩn" (virtual).

    Args:
        phan_than: Phần thân văn bản (giữa Đầu và Cuối)

    Returns:
        Danh sách đối tượng Chuong (chứa danh sách Dieu bên trong)
    """
    if not phan_than.strip():
        return []

    lines = phan_than.split("\n")
    chuong_list: List[Chuong] = []
    current_chuong: Optional[Chuong] = None
    pending_chuong_title: Optional[str] = None  # Tiêu đề chương ở dòng tiếp

    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue

        # --- Check CHƯƠNG ---
        chuong_match = CHUONG_PATTERN.match(stripped)
        if chuong_match:
            so_chuong = chuong_match.group(1)
            ten_chuong = chuong_match.group(2).strip() if chuong_match.group(2) else ""

            # Tạo Chương mới
            current_chuong = Chuong(
                so_chuong=so_chuong,
                ten_chuong=ten_chuong,
            )
            chuong_list.append(current_chuong)

            # Nếu tiêu đề rỗng → đánh dấu cần tìm ở dòng tiếp
            if not ten_chuong:
                pending_chuong_title = so_chuong
            else:
                pending_chuong_title = None
            continue

        # --- Check tiêu đề chương ở dòng tiếp theo ---
        if pending_chuong_title and current_chuong:
            # Dòng tiêu đề thường IN HOA hoặc là text bình thường
            # Kiểm tra không phải "Điều X"
            if not DIEU_PATTERN.match(stripped):
                current_chuong.ten_chuong = stripped
                pending_chuong_title = None
                continue

        # --- Check ĐIỀU ---
        dieu_match = DIEU_PATTERN.match(stripped)
        if dieu_match:
            so_dieu = dieu_match.group(1)
            ten_dieu = dieu_match.group(2).strip() if dieu_match.group(2) else ""

            # Nếu tiêu đề rỗng → tìm ở dòng tiếp
            if not ten_dieu and i + 1 < len(lines):
                next_line = lines[i + 1].strip()
                if next_line and not DIEU_PATTERN.match(next_line) and not CHUONG_PATTERN.match(next_line):
                    ten_dieu = next_line

            # Làm sạch tiêu đề
            ten_dieu = ten_dieu.strip(".").strip()

            dieu_obj = Dieu(so_dieu=so_dieu, ten_dieu=ten_dieu)

            # Nếu chưa có chương nào → tạo chương ẩn
            if current_chuong is None:
                current_chuong = Chuong(so_chuong="0", ten_chuong="")
                chuong_list.append(current_chuong)

            # Kiểm tra trùng số điều trong chương hiện tại
            existing = [d.so_dieu for d in current_chuong.dieu]
            if so_dieu not in existing:
                current_chuong.dieu.append(dieu_obj)

            pending_chuong_title = None
            continue

    return chuong_list


# =============================================================================
# TIỆN ÍCH
# =============================================================================

def normalize_text_for_parsing(text: str) -> str:
    """
    Chuẩn hóa text trước khi parse — nối các dòng bị tách không hợp lệ.

    VBPL thường tách "Chương" và "Điều" sang dòng riêng:
    - "Chương\nI\n..." → "Chương I\n..."
    - "Điều\n1. Phạm vi" → "Điều 1. Phạm vi"
    """
    lines = text.split("\n")
    result = []
    i = 0

    while i < len(lines):
        line = lines[i].strip()

        # "Chương" đứng riêng → nối với dòng tiếp (số)
        if re.match(r"^(?:CHƯƠNG|Chương)$", line, re.IGNORECASE) and i + 1 < len(lines):
            next_line = lines[i + 1].strip()
            if next_line and re.match(rf"^{_NUM_CHUONG}$", next_line):
                result.append(f"Chương {next_line}")
                i += 2
                continue

        # "Điều" đứng riêng → nối với dòng tiếp (số + tiêu đề)
        if re.match(r"^Điều$", line, re.IGNORECASE) and i + 1 < len(lines):
            next_line = lines[i + 1].strip()
            if next_line and re.match(r"^\d+", next_line):
                result.append(f"Điều {next_line}")
                i += 2
                continue

        result.append(line)
        i += 1

    return "\n".join(result)
