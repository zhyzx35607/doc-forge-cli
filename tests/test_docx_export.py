from __future__ import annotations

import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree

from docx import Document
import pytest

from doc_forge.docx_export import export_docx


def _tiny_png() -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        checksum = zlib.crc32(kind + payload)
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", checksum)

    signature = b"\x89PNG\r\n\x1a\n"
    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\x00\x20\x70\xaa")
    return signature + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def test_docx_cli_exports_editable_markdown_formatting(tmp_path: Path) -> None:
    source = tmp_path / "输入.md"
    source.write_text(
        "# 导出标题\n\n## 二级标题\n\n"
        "- 无序项目\n- **加粗文本**\n\n"
        "1. 有序项目\n\n[外部链接](https://example.org/guide)\n\n"
        "```python\nprint('可编辑代码')\n```\n",
        encoding="utf-8",
    )
    output = tmp_path / "结果" / "导出.docx"

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "docx",
            str(source),
            "-o",
            str(output),
            "--toc",
            "--header",
            "审阅组",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert output.is_file()
    with zipfile.ZipFile(output) as archive:
        document = ElementTree.fromstring(archive.read("word/document.xml"))
        relationships = ElementTree.fromstring(archive.read("word/_rels/document.xml.rels"))
        header = ElementTree.fromstring(archive.read("word/header1.xml"))
        footer = ElementTree.fromstring(archive.read("word/footer1.xml"))

    word = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs = document.findall(f".//{word}p")
    text = "".join(node.text or "" for node in document.findall(f".//{word}t"))
    styles = [
        paragraph.find(f"{word}pPr/{word}pStyle").get(f"{word}val")
        for paragraph in paragraphs
        if paragraph.find(f"{word}pPr/{word}pStyle") is not None
    ]

    assert all(value in text for value in ("导出标题", "二级标题", "无序项目", "有序项目", "可编辑代码"))
    assert "Heading1" in styles and "Heading2" in styles
    assert "ListBullet" in styles and "ListNumber" in styles
    assert Document(output).styles["Heading 1"].paragraph_format.page_break_before is True
    fields = [node.text or "" for node in document.findall(f".//{word}instrText")]
    assert any('TOC \\o "1-6"' in field for field in fields)
    header_text = "".join(node.text or "" for node in header.findall(f".//{word}t"))
    footer_text = "".join(node.text or "" for node in footer.findall(f".//{word}t"))
    assert "审阅组" in header_text
    assert "第" in footer_text and "页" in footer_text
    assert any(
        relation.get("Target") == "https://example.org/guide"
        and relation.get("TargetMode") == "External"
        for relation in relationships
    )


def test_docx_cli_embeds_local_image_and_table(tmp_path: Path) -> None:
    image = tmp_path / "流程图.png"
    image.write_bytes(_tiny_png())
    source = tmp_path / "图文说明.md"
    source.write_text(
        "# 图文交付说明\n\n"
        "| 阶段 | 交付物 |\n| --- | --- |\n| 校对 | 可编辑文档 |\n\n"
        "![本地流程图](流程图.png)\n",
        encoding="utf-8",
    )
    output = tmp_path / "图文说明.docx"

    result = subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "docx", str(source), "-o", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert output.is_file() and output.stat().st_size > 1_000
    document = Document(output)
    assert "图文交付说明" in [paragraph.text for paragraph in document.paragraphs]
    assert len(document.tables) == 1
    assert [cell.text for cell in document.tables[0].rows[1].cells] == ["校对", "可编辑文档"]
    assert len(document.inline_shapes) == 1

    with zipfile.ZipFile(output) as archive:
        image_paths = [name for name in archive.namelist() if name.startswith("word/media/")]
        assert len(image_paths) == 1
        assert archive.read(image_paths[0]) == image.read_bytes()


def test_docx_export_rejects_wrong_extensions_and_overwrite(tmp_path: Path) -> None:
    invalid_source = tmp_path / "source.txt"
    invalid_source.write_text("# 标题", encoding="utf-8")
    with pytest.raises(ValueError, match="必须是 Markdown 文件"):
        export_docx(invalid_source, tmp_path / "output.docx")

    source = tmp_path / "source.md"
    source.write_text("# 标题", encoding="utf-8")
    with pytest.raises(ValueError, match=r"必须以 \.docx 结尾"):
        export_docx(source, tmp_path / "output.txt")
    with pytest.raises(ValueError, match="不能覆盖 Markdown 源文件"):
        export_docx(source, source)
