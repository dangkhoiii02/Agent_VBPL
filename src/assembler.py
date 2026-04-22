# -*- coding: utf-8 -*-
"""
Assembler — Ghép nối kết quả từ Regex Parser + PhoBERT NER, validate, export JSON.
"""

import json
from datetime import datetime
from typing import List, Optional

from src.models.schema import (
    ThuocTinh, Chuong, VanBanLienQuan,
    MetadataHeThong, VanBanPhapLuat
)


def merge_results(
    doc_id: str,
    thuoc_tinh: Optional[ThuocTinh] = None,
    can_cu: Optional[List[str]] = None,
    chuong_list: Optional[List[Chuong]] = None,
    van_ban_lien_quan: Optional[VanBanLienQuan] = None,
    source_url: Optional[str] = None,
) -> VanBanPhapLuat:
    """
    Merge kết quả từ các nhánh xử lý vào object VanBanPhapLuat tổng.

    Args:
        doc_id: ID định danh (từ VBPL hoặc filename)
        thuoc_tinh: Siêu dữ liệu (từ PhoBERT NER)
        can_cu: Danh sách căn cứ (từ Regex)
        chuong_list: Danh sách chương (từ Regex State Machine)
        van_ban_lien_quan: Văn bản liên quan (nếu có)
        source_url: URL nguồn

    Returns:
        VanBanPhapLuat object đã validate
    """
    metadata = MetadataHeThong(
        ngay_crawl=datetime.now().isoformat(),
        source_url=source_url,
    )

    van_ban = VanBanPhapLuat(
        _id=doc_id,
        thuoc_tinh=thuoc_tinh or ThuocTinh(),
        van_ban_lien_quan=van_ban_lien_quan or VanBanLienQuan(),
        can_cu=can_cu or [],
        chuong=chuong_list or [],
        metadata_he_thong=metadata,
    )

    return van_ban


def export_json(van_ban: VanBanPhapLuat, file_path: str, indent: int = 2) -> str:
    """
    Xuất VanBanPhapLuat ra file JSON chuẩn tiếng Việt.

    Args:
        van_ban: Object VanBanPhapLuat đã validate
        file_path: Đường dẫn file output
        indent: Số khoảng trắng indent

    Returns:
        Đường dẫn file đã xuất
    """
    van_ban.to_file(file_path, indent=indent)
    return file_path
