# -*- coding: utf-8 -*-
"""
DOC Converter — Chuyển đổi file .doc sang .docx bằng macOS textutil.

Sử dụng lệnh textutil (có sẵn trên macOS) để convert.
Không cần cài LibreOffice hay Microsoft Word.
"""

import os
import subprocess
import tempfile
from pathlib import Path


def convert_doc_to_docx(doc_path: str, output_path: str = None) -> str:
    """
    Chuyển đổi file .doc sang .docx bằng textutil (macOS).

    Args:
        doc_path: Đường dẫn file .doc
        output_path: Đường dẫn file .docx output (mặc định: cùng thư mục, đổi extension)

    Returns:
        Đường dẫn file .docx đã tạo

    Raises:
        FileNotFoundError: Nếu file .doc không tồn tại
        RuntimeError: Nếu textutil không khả dụng hoặc conversion thất bại
    """
    if not os.path.exists(doc_path):
        raise FileNotFoundError(f"Không tìm thấy file: {doc_path}")

    if output_path is None:
        output_path = str(Path(doc_path).with_suffix(".docx"))

    # Tạo thư mục output nếu cần
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    try:
        result = subprocess.run(
            ["textutil", "-convert", "docx", doc_path, "-output", output_path],
            capture_output=True,
            text=True,
            timeout=60,
        )

        if result.returncode != 0:
            raise RuntimeError(
                f"textutil thất bại (code {result.returncode}): {result.stderr}"
            )

        if not os.path.exists(output_path):
            raise RuntimeError(f"File output không được tạo: {output_path}")

        return output_path

    except FileNotFoundError:
        raise RuntimeError(
            "textutil không tìm thấy. Tool này chỉ hoạt động trên macOS."
        )


def batch_convert_doc_to_docx(
    input_dir: str,
    output_dir: str = None,
    verbose: bool = True,
) -> dict:
    """
    Batch convert tất cả file .doc trong thư mục sang .docx.

    Args:
        input_dir: Thư mục chứa file .doc
        output_dir: Thư mục output (mặc định: cùng thư mục)
        verbose: In thông tin

    Returns:
        Dict với success, failed counts và danh sách file đã convert
    """
    doc_files = sorted([
        f for f in os.listdir(input_dir)
        if f.lower().endswith(".doc") and not f.lower().endswith(".docx")
    ])

    if not doc_files:
        if verbose:
            print(f"❌ Không tìm thấy file .doc trong: {input_dir}")
        return {"success": 0, "failed": 0, "converted": []}

    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    if verbose:
        print(f"📂 Tìm thấy {len(doc_files)} file .doc")

    converted = []
    failed = []

    for doc_file in doc_files:
        doc_path = os.path.join(input_dir, doc_file)
        docx_name = Path(doc_file).stem + ".docx"

        if output_dir:
            docx_path = os.path.join(output_dir, docx_name)
        else:
            docx_path = os.path.join(input_dir, docx_name)

        # Bỏ qua nếu file .docx đã tồn tại
        if os.path.exists(docx_path):
            if verbose:
                print(f"  ⏭  Bỏ qua (đã có .docx): {doc_file}")
            continue

        try:
            convert_doc_to_docx(doc_path, docx_path)
            converted.append(docx_path)
            if verbose:
                print(f"  ✅ {doc_file} → {docx_name}")
        except Exception as e:
            failed.append({"file": doc_file, "error": str(e)})
            if verbose:
                print(f"  ❌ {doc_file}: {e}")

    if verbose:
        print(f"\n📊 Kết quả: {len(converted)} thành công, {len(failed)} thất bại")

    return {
        "success": len(converted),
        "failed": len(failed),
        "converted": converted,
        "errors": failed,
    }


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Sử dụng: python doc_converter.py <thư_mục_chứa_.doc>")
        sys.exit(1)

    result = batch_convert_doc_to_docx(sys.argv[1])
    print(f"\nTổng: {result['success']} converted, {result['failed']} failed")
