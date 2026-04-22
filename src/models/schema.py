# -*- coding: utf-8 -*-
"""
Pydantic V2 Models — Định nghĩa cấu trúc JSON chuẩn cho văn bản pháp luật.

Mọi dữ liệu từ các module trích xuất đều phải validate qua các class này
trước khi xuất file JSON cuối cùng.
"""

from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from datetime import datetime


class ThuocTinh(BaseModel):
    """Thuộc tính siêu dữ liệu của văn bản pháp luật."""

    ten_van_ban: str = Field(default="", description="Tên đầy đủ của văn bản")
    tinh_trang_hieu_luc: str = Field(default="", description="Trạng thái hiệu lực (Còn hiệu lực / Hết hiệu lực / Chưa có hiệu lực)")
    so_ky_hieu: str = Field(default="", description="Số ký hiệu, VD: 11/2026/TT-BCT")
    ngay_ban_hanh: str = Field(default="", description="Ngày ban hành, VD: 27/02/2026")
    noi_ban_hanh: str = Field(default="", description="Nơi ban hành, VD: Hà Nội")
    loai_van_ban: str = Field(default="", description="Loại văn bản: Thông tư, Nghị định, Luật...")
    ngay_co_hieu_luc: str = Field(default="", description="Ngày có hiệu lực")
    nguon_thu_thap: str = Field(default="", description="Nguồn thu thập")
    co_quan_ban_hanh: str = Field(default="", description="Cơ quan ban hành, VD: Bộ Công Thương")
    chuc_danh: str = Field(default="", description="Chức danh người ký, VD: Thứ trưởng")
    nguoi_ky: str = Field(default="", description="Tên người ký, VD: Trương Thanh Hoài")
    pham_vi: str = Field(default="", description="Phạm vi áp dụng, VD: Toàn quốc")


class Dieu(BaseModel):
    """Một điều trong văn bản pháp luật."""

    so_dieu: str = Field(..., description="Số điều, VD: 1, 2, 3a")
    ten_dieu: str = Field(default="", description="Tên/Tiêu đề điều, VD: Phạm vi điều chỉnh")


class Chuong(BaseModel):
    """Một chương trong văn bản pháp luật, chứa danh sách các điều."""

    so_chuong: str = Field(..., description="Số chương (La Mã hoặc Ả Rập), VD: I, II, III")
    ten_chuong: str = Field(default="", description="Tên chương, VD: QUY ĐỊNH CHUNG")
    dieu: List[Dieu] = Field(default_factory=list, description="Danh sách các Điều thuộc chương")


class VanBanLienQuan(BaseModel):
    """Các văn bản pháp luật liên quan."""

    van_ban_can_cu: List[str] = Field(default_factory=list, description="Danh sách ID các văn bản căn cứ")
    van_ban_bi_bai_bo: List[str] = Field(default_factory=list, description="Danh sách ID văn bản bị bãi bỏ")

    class Config:
        extra = "allow"  # Cho phép thêm các trường khác (van_ban_sua_doi, etc.)


class MetadataHeThong(BaseModel):
    """Metadata hệ thống - thông tin crawl."""

    ngay_crawl: str = Field(default="", description="Ngày giờ crawl (ISO format)")
    source_url: Optional[str] = Field(default=None, description="URL nguồn")
    doc_url: Optional[str] = Field(default=None, description="URL file .doc/.docx")
    pdf_url: Optional[str] = Field(default=None, description="URL file .pdf")


class VanBanPhapLuat(BaseModel):
    """
    Model tổng — Cấu trúc hoàn chỉnh của một văn bản pháp luật.

    Đây là class gốc mà mọi output cuối cùng phải validate qua.
    """

    id: str = Field(..., alias="_id", description="ID định danh (từ VBPL)")
    thuoc_tinh: ThuocTinh = Field(default_factory=ThuocTinh, description="Thuộc tính siêu dữ liệu")
    van_ban_lien_quan: VanBanLienQuan = Field(
        default_factory=VanBanLienQuan,
        description="Văn bản liên quan"
    )
    can_cu: List[str] = Field(default_factory=list, description="Danh sách căn cứ pháp lý (full text)")
    chuong: List[Chuong] = Field(default_factory=list, description="Danh sách chương (chứa các điều)")
    metadata_he_thong: MetadataHeThong = Field(
        default_factory=MetadataHeThong,
        description="Metadata hệ thống"
    )

    class Config:
        populate_by_name = True  # Cho phép dùng cả "_id" và "id"

    def to_json(self, indent: int = 2) -> str:
        """Xuất JSON chuẩn tiếng Việt (ensure_ascii=False)."""
        import json
        data = self.model_dump(by_alias=True)
        return json.dumps(data, ensure_ascii=False, indent=indent)

    def to_file(self, file_path: str, indent: int = 2) -> None:
        """Xuất ra file JSON."""
        import os
        os.makedirs(os.path.dirname(file_path) or ".", exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(self.to_json(indent=indent))
