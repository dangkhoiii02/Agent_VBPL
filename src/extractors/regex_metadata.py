# -*- coding: utf-8 -*-
"""
Regex Metadata Extractor — Fallback trích xuất siêu dữ liệu bằng regex.

Module này bổ sung cho PhoBERT NER, xử lý các trường hợp:
1. PhoBERT không nhận dạng được (F1=0 cho NGAY_BAN_HANH)
2. File docx thiếu header/footer (metadata trong table)
3. Fallback khi model chưa train

Ưu tiên: PhoBERT NER > Regex > Trống
"""

import re
import unicodedata
from typing import Optional

from src.models.schema import ThuocTinh


# Mapping chuẩn hóa loại văn bản
LOAI_VB_CANONICAL = {
    "NGHỊ QUYẾT LIÊN TỊCH": "Nghị quyết liên tịch",
    "THÔNG TƯ LIÊN TỊCH": "Thông tư liên tịch",
    "NGHỊ QUYẾT": "Nghị quyết",
    "NGHỊ ĐỊNH": "Nghị định",
    "THÔNG TƯ": "Thông tư",
    "QUYẾT ĐỊNH": "Quyết định",
    "LUẬT": "Luật",
    "PHÁP LỆNH": "Pháp lệnh",
    "LỆNH": "Lệnh",
    "CHỈ THỊ": "Chỉ thị",
    "BỘ LUẬT": "Bộ luật",
    "HIẾN PHÁP": "Hiến pháp",
}


def vn_title_case(text: str) -> str:
    """Title case tiếng Việt: chỉ viết hoa chữ cái đầu tiên."""
    if not text:
        return text
    text = text.strip()
    return text[0].upper() + text[1:].lower()


def normalize_loai_van_ban(raw: str) -> str:
    """Chuẩn hóa loại văn bản về dạng canonical."""
    if not raw:
        return raw
    upper = raw.strip().upper()
    return LOAI_VB_CANONICAL.get(upper, vn_title_case(raw))


def normalize(text: str) -> str:
    """Chuẩn hóa Unicode + whitespace."""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\xa0", " ").replace("\t", " ")
    text = re.sub(r"  +", " ", text)
    return text.strip()


def extract_metadata_regex(raw_text: str) -> ThuocTinh:
    """
    Trích xuất siêu dữ liệu bằng regex từ toàn bộ raw text.
    
    Args:
        raw_text: Toàn bộ văn bản (chưa cắt khối)
    
    Returns:
        ThuocTinh object với các trường đã tìm được
    """
    text = normalize(raw_text)
    
    data = {}
    
    # --- SỐ KÝ HIỆU ---
    # Pattern: "Số: 11/2026/TT-BCT" hoặc "Số 72/2025/UBTVQH15-CP-ĐCTUBTWMTTQVN"
    so_hieu_match = re.search(
        r"Số\s*:\s*([^\n]+?)(?:\n|$)",
        text, re.IGNORECASE
    )
    if so_hieu_match:
        data["so_ky_hieu"] = so_hieu_match.group(1).strip().rstrip(".")
    else:
        # Thử pattern trong bảng: "Số: XX | ..."
        so_hieu_match2 = re.search(
            r"Số\s*:\s*([0-9]+[^\n|]*?)(?:\s*\||$)",
            text, re.IGNORECASE
        )
        if so_hieu_match2:
            data["so_ky_hieu"] = so_hieu_match2.group(1).strip().rstrip(".")
    
    # --- NGÀY BAN HÀNH + NƠI BAN HÀNH ---
    # Pattern: "Hà Nội, ngày DD tháng MM năm YYYY" (đầu dòng hoặc sau khoảng trắng)
    noi_ngay_match = re.search(
        r"(?:^|\n)\s*([A-ZÀ-Ỹ][a-zà-ỹ]+(?:\s+[A-ZÀ-Ỹ][a-zà-ỹ]+)*)\s*,\s*ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})",
        text
    )
    if noi_ngay_match:
        data["noi_ban_hanh"] = noi_ngay_match.group(1).strip()
        d, m, y = noi_ngay_match.group(2), noi_ngay_match.group(3), noi_ngay_match.group(4)
        data["ngay_ban_hanh"] = f"{d.zfill(2)}/{m.zfill(2)}/{y}"
    else:
        ngay_match = re.search(
            r"ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})",
            text, re.IGNORECASE
        )
        if ngay_match:
            d, m, y = ngay_match.group(1), ngay_match.group(2), ngay_match.group(3)
            data["ngay_ban_hanh"] = f"{d.zfill(2)}/{m.zfill(2)}/{y}"
        else:
            # Pattern: "DD/MM/YYYY" standalone
            ngay_match2 = re.search(r"\b(\d{2}/\d{2}/\d{4})\b", text)
            if ngay_match2:
                data["ngay_ban_hanh"] = ngay_match2.group(1)
    
    # --- LOẠI VĂN BẢN ---
    LOAI_VB_PATTERNS = [
        "NGHỊ QUYẾT LIÊN TỊCH", "THÔNG TƯ LIÊN TỊCH",
        "NGHỊ QUYẾT", "NGHỊ ĐỊNH", "THÔNG TƯ", "QUYẾT ĐỊNH",
        "LUẬT", "PHÁP LỆNH", "LỆNH", "CHỈ THỊ",
        "BỘ LUẬT", "HIẾN PHÁP",
    ]
    for loai in LOAI_VB_PATTERNS:
        # Tìm dòng chứa loại VB (thường IN HOA, đứng riêng)
        pattern = rf"^{re.escape(loai)}\s*$"
        if re.search(pattern, text, re.MULTILINE | re.IGNORECASE):
            data["loai_van_ban"] = normalize_loai_van_ban(loai)
            break
    
    # --- CƠ QUAN BAN HÀNH ---
    # Pattern: dòng IN HOA trước "Số:" hoặc sau "CỘNG HÒA..."
    co_quan_patterns = [
        # "BỘ CÔNG THƯƠNG" hoặc "ỦY BAN THƯỜNG VỤ QUỐC HỘI"
        re.compile(r"^((?:BỘ|ỦY BAN|HỘI ĐỒNG|CHÍNH PHỦ|QUỐC HỘI|TỔNG CỤC|SỞ|UBND)[A-ZÀ-Ỹ\s\-,]+)$", re.MULTILINE),
    ]
    for pattern in co_quan_patterns:
        match = pattern.search(text)
        if match:
            co_quan = match.group(1).strip()
            # Loại bỏ "CỘNG HÒA..." và các tiêu đề chung
            if "CỘNG HÒA" not in co_quan and "ĐỘC LẬP" not in co_quan and len(co_quan) > 3:
                data["co_quan_ban_hanh"] = co_quan.title()
                break
    
    # Nếu không tìm thấy, thử pattern "... ban hành ..."
    if "co_quan_ban_hanh" not in data:
        ban_hanh_match = re.search(
            r"((?:Ủy ban|Bộ|Chính phủ|Quốc hội|Hội đồng)[^,\n]+?)(?:\s+ban\s+hành|\s+quyết\s+định)",
            text, re.IGNORECASE
        )
        if ban_hanh_match:
            data["co_quan_ban_hanh"] = ban_hanh_match.group(1).strip()
    
    # --- TÊN VĂN BẢN ---
    # Thường nằm ngay sau loại văn bản
    if data.get("loai_van_ban"):
        loai = data["loai_van_ban"].upper()
        # Tìm dòng sau loại VB
        loai_idx = text.upper().find(loai)
        if loai_idx >= 0:
            after_loai = text[loai_idx + len(loai):].strip()
            # Lấy text đến "Căn cứ" hoặc "Chương" hoặc "Điều"
            ten_match = re.match(
                r"^(.+?)(?=\n\s*Căn\s+cứ|\n\s*Chương|\n\s*Điều|\n\s*$)",
                after_loai, re.DOTALL | re.IGNORECASE
            )
            if ten_match:
                ten = ten_match.group(1).strip()
                # Clean up
                ten = re.sub(r"\s+", " ", ten).strip().rstrip(",.")
                # Loại bỏ trailing text IN HOA (thường là tên cơ quan lặp lại)
                # VD: "Về việc ban hành... CHÍNH PHỦ - ỦY BAN..."
                ten = re.sub(
                    r"\s+(?:[A-ZÀ-Ỹ][A-ZÀ-Ỹ\s\-,]+){3,}$",
                    "", ten
                ).strip().rstrip(",.")
                if len(ten) > 5:
                    data["ten_van_ban"] = ten
    
    # --- CHỨC DANH + NGƯỜI KÝ ---
    # Pattern cuối VB: "KT. BỘ TRƯỞNG\nTHỨ TRƯỞNG\nNguyễn Văn A"
    chuc_danh_patterns = [
        re.compile(r"(?:KT\.\s*)?(BỘ TRƯỞNG|THỦ TƯỚNG|CHỦ TỊCH|TỔNG GIÁM ĐỐC|CỤC TRƯỞNG|GIÁM ĐỐC|CHÁNH ÁN)", re.IGNORECASE),
        re.compile(r"(THỨ TRƯỞNG|PHÓ THỦ TƯỚNG|PHÓ CHỦ TỊCH|PHÓ CỤC TRƯỞNG|PHÓ GIÁM ĐỐC)", re.IGNORECASE),
    ]
    
    # Tìm từ cuối VB lên
    lines = text.split("\n")
    for i in range(len(lines) - 1, max(len(lines) - 30, -1), -1):
        line = lines[i].strip()
        for pattern in chuc_danh_patterns:
            if pattern.match(line):
                data["chuc_danh"] = vn_title_case(line)
                # Tìm người ký (dòng tiếp theo có tên người)
                for j in range(i + 1, min(i + 5, len(lines))):
                    name_line = lines[j].strip()
                    # Tên người Việt: 2-5 từ, mỗi từ viết hoa
                    if name_line and re.match(r"^[A-ZÀ-Ỹ][a-zà-ỹ]+(?:\s+[A-ZÀ-Ỹ][a-zà-ỹ]+){1,4}$", name_line):
                        data["nguoi_ky"] = name_line
                        break
                    elif name_line and re.match(r"^[A-ZÀ-Ỹ\s]+$", name_line) and len(name_line.split()) <= 5 and len(name_line) > 3:
                        data["nguoi_ky"] = name_line.title()
                        break
                break
        if "chuc_danh" in data:
            break
    
    # Nếu vẫn không tìm thấy, thử "Nơi nhận" để tìm khu vực chữ ký
    if "chuc_danh" not in data:
        noi_nhan_idx = text.lower().find("nơi nhận")
        if noi_nhan_idx > 0:
            # Tìm ngược lên từ "Nơi nhận"
            before_nn = text[:noi_nhan_idx]
            before_lines = before_nn.split("\n")
            for i in range(len(before_lines) - 1, max(len(before_lines) - 10, -1), -1):
                line = before_lines[i].strip()
                for pattern in chuc_danh_patterns:
                    if pattern.match(line):
                        data["chuc_danh"] = vn_title_case(line)
                        break
                if "chuc_danh" in data:
                    break
    
    # --- FALLBACK: Trích xuất từ dòng pipe-separated (body tables) ---
    # Body tables thường có dạng: "TM. CHÍNH PHỦ\nTHỦ TƯỚNG\n\nPhạm Minh Chính | TM. ỦY BAN..."
    if "nguoi_ky" not in data:
        name_pattern = re.compile(r"[A-ZÀ-Ỹ][a-zà-ỹ]+(?:\s+[A-ZÀ-Ỹ][a-zà-ỹ]+){1,4}")
        for line in lines:
            if "|" in line:
                # Mỗi cell trong pipe-separated row
                cells = line.split("|")
                for cell in cells:
                    cell = cell.strip()
                    # Tìm chức danh trong cell
                    for pattern in chuc_danh_patterns:
                        if pattern.search(cell):
                            if "chuc_danh" not in data:
                                cd_match = pattern.search(cell)
                                if cd_match:
                                    data["chuc_danh"] = vn_title_case(cd_match.group(1) if cd_match.lastindex else cd_match.group(0))
                            # Tìm tên người ký trong cùng cell
                            names = name_pattern.findall(cell)
                            for name in names:
                                # Loại bỏ các từ không phải tên người
                                if not re.search(r"(?:Mặt trận|Quốc hội|Chính phủ|Ủy ban|Hội đồng|Đoàn|Ban|Trung ương)", name):
                                    data["nguoi_ky"] = name
                                    break
                            if "nguoi_ky" in data:
                                break
                    if "nguoi_ky" in data:
                        break
    
    return ThuocTinh(**data)


def merge_metadata(
    ner_result: ThuocTinh,
    regex_result: ThuocTinh,
) -> ThuocTinh:
    """
    Merge kết quả từ PhoBERT NER và Regex fallback.
    
    Ưu tiên: NER > Regex > Trống
    """
    merged = {}
    
    for field in [
        "ten_van_ban", "tinh_trang_hieu_luc", "so_ky_hieu",
        "ngay_ban_hanh", "noi_ban_hanh", "loai_van_ban", "ngay_co_hieu_luc",
        "nguon_thu_thap", "co_quan_ban_hanh", "chuc_danh",
        "nguoi_ky", "pham_vi",
    ]:
        ner_val = getattr(ner_result, field, "")
        regex_val = getattr(regex_result, field, "")
        
        # Ưu tiên NER nếu có giá trị
        if ner_val:
            merged[field] = ner_val
        elif regex_val:
            merged[field] = regex_val
    
    # Chuẩn hóa loại văn bản
    if merged.get("loai_van_ban"):
        merged["loai_van_ban"] = normalize_loai_van_ban(merged["loai_van_ban"])
    
    return ThuocTinh(**merged)
