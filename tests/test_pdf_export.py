from __future__ import annotations

import struct
import subprocess
import zlib
from pathlib import Path

from pypdf import PdfReader


def _write_png(path: Path) -> None:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    width, height = 32, 16
    scanlines = b"".join(
        b"\0" + bytes((42, 116, 196)) * width for _ in range(height)
    )
    image = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(scanlines))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(image)


def _bookmarks(items: list):
    for item in items:
        if isinstance(item, list):
            yield from _bookmarks(item)
        else:
            yield item


def test_pdf_cli_renders_chinese_content_navigation_and_local_images(
    tmp_path: Path,
) -> None:
    source = tmp_path / "长文.md"
    image = tmp_path / "本地图.png"
    _write_png(image)
    rows = "\n".join(f"| 第 {number} 项 | 说明内容 {number} |" for number in range(1, 61))
    long_code = "路径" * 60 + "行尾标记"
    font = subprocess.run(
        ["fc-match", "--format=%{file}", "Noto Sans CJK SC"],
        text=True,
        capture_output=True,
        check=True,
    ).stdout.strip()
    assert font and Path(font).is_file()
    source.write_text(
        "# 离线文档指南\n\n"
        "[跳转至表格](#跨页数据表)\n\n"
        "![本地流程图](本地图.png)\n\n"
        "## 中文排版\n\n中文内容应可检索并清晰打印。\n\n"
        "### 中文字体检查\n\n指定字体应嵌入输出，并可在离线阅读器中使用。\n\n"
        "## 跨页数据表\n\n| 记录编号 | 离线复核说明 |\n| --- | --- |\n"
        f"{rows}\n\n"
        "## 代码示例\n\n```text\n"
        f"{long_code}\n"
        "print('本地生成')\n```\n",
        encoding="utf-8",
    )
    output = tmp_path / "离线指南.pdf"

    result = subprocess.run(
        [
            "doc-forge",
            "pdf",
            str(source),
            "-o",
            str(output),
            "--title",
            "打印版离线指南",
            "--page-size",
            "A5",
            "--margin",
            "16mm",
            "--font",
            font,
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert output.is_file()
    pdf = PdfReader(output)
    assert len(pdf.pages) >= 3
    text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    for expected in ("打印版离线指南", "中文排版", "说明内容 60", "行尾标记"):
        assert expected in text
    assert pdf.metadata.title == "打印版离线指南"
    assert round(float(pdf.pages[0].mediabox.width)) == 420
    assert round(float(pdf.pages[0].mediabox.height)) == 595
    assert any(page.images for page in pdf.pages)
    assert sum("记录编号" in (page.extract_text() or "") for page in pdf.pages) >= 2

    font_objects = [
        descendant.get_object()
        for page in pdf.pages
        for font_ref in page["/Resources"]["/Font"].values()
        for descendant in font_ref.get_object().get("/DescendantFonts", [font_ref])
    ]
    assert any(
        "DocForgeCustom" in str(font.get("/BaseFont", ""))
        and font.get("/FontDescriptor")
        and any(
            font["/FontDescriptor"].get_object().get(key)
            for key in ("/FontFile", "/FontFile2", "/FontFile3")
        )
        for font in font_objects
    )

    bookmarks = list(_bookmarks(pdf.outline))
    titles = {item.title for item in bookmarks}
    assert {"中文排版", "中文字体检查", "跨页数据表", "代码示例"} <= titles
    bookmark = next(item for item in bookmarks if item.title == "跨页数据表")
    target_page = pdf.get_destination_page_number(bookmark)
    assert target_page >= 1
    linked_pages = []
    for page in pdf.pages:
        for annotation in page.get("/Annots", []):
            link = annotation.get_object()
            action = link.get("/A")
            if action and action.get("/S") == "/GoTo":
                linked_pages.append(pdf.get_destination_page_number(action["/D"]))
            elif link.get("/Dest") is not None:
                destination = pdf.named_destinations.get(str(link["/Dest"]))
                if destination is not None:
                    linked_pages.append(pdf.get_destination_page_number(destination))
    assert sum(page == target_page for page in linked_pages) >= 2
