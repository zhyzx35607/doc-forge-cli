from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from docx import Document
import pytest

from doc_forge.docx_export import export_docx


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


def test_docx_cli_exports_real_example_and_reopens_for_editing(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[1] / "examples/docx_export/示例.md"
    output = tmp_path / "交付文档" / "审阅稿.docx"

    result = subprocess.run(
        [
            sys.executable, "-m", "doc_forge.cli", "docx", str(source),
            "--output", str(output), "--title", "交接审阅稿",
        ],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert output.is_file() and output.stat().st_size > 1_000
    document = Document(output)
    paragraphs = {paragraph.text: paragraph for paragraph in document.paragraphs}
    assert paragraphs["项目交接说明"].style.name == "Heading 1"
    assert paragraphs["交付流程"].style.name == "Heading 2"
    assert paragraphs["导出前"].style.name == "Heading 3"
    assert any("供同事接手时查阅和更新" in text for text in paragraphs)
    assert any("uv run doc-forge docx" in text and "--title" in text for text in paragraphs)
    assert document.core_properties.title == "交接审阅稿"
    assert document.sections[0].header.paragraphs[0].text == "交接审阅稿"
    assert len(document.tables) == 1
    assert [cell.text for cell in document.tables[0].rows[1].cells] == [
        "标题与目录", "章节层级清晰，目录可导航", "文档维护人",
    ]
    assert len(document.inline_shapes) == 1

    with zipfile.ZipFile(output) as archive:
        image_paths = [name for name in archive.namelist() if name.startswith("word/media/")]
        assert len(image_paths) == 1
        assert archive.read(image_paths[0]) == (source.parent / "assets/交付流程.png").read_bytes()
        numbering = ElementTree.fromstring(archive.read("word/numbering.xml"))

    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    word = "{" + ns["w"] + "}"
    list_ids = []
    for text, expected_start in (
        ("整理 Markdown 正文和需要随文交付的本地图片。", "1"),
        ("在 Word 或 LibreOffice 中打开导出的 DOCX。", "1"),
        ("更新目录，并检查标题与正文是否对应。", "3"),
    ):
        num_id = paragraphs[text]._p.pPr.numPr.numId.val
        list_ids.append(num_id)
        num = numbering.find(f"w:num[@w:numId='{num_id}']/w:abstractNumId", ns)
        abstract_id = num.get(f"{word}val")
        start = numbering.find(
            f"w:abstractNum[@w:abstractNumId='{abstract_id}']/w:lvl/w:start", ns,
        )
        assert start.get(f"{word}val") == expected_start
    assert len(set(list_ids)) == 3
    continuation = paragraphs["这段说明属于同一个步骤，继续编辑时不应多出编号。"]
    assert continuation._p.pPr.numPr is None
    nested = paragraphs["表格复核时，逐项检查交付要求与复核人。"]
    assert nested.style.name == "List Bullet 2" and nested._p.pPr.numPr is not None

    document.tables[0].cell(1, 1).text = "已完成复核"
    document.save(output)
    reopened = Document(output)
    assert reopened.tables[0].cell(1, 1).text == "已完成复核"
    assert len(reopened.inline_shapes) == 1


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
