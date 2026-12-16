from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from docx import Document
from docx.oxml.ns import qn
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


def test_docx_export_preserves_table_text_and_surrounding_paragraphs(tmp_path: Path) -> None:
    source = tmp_path / "表格.md"
    source.write_text(
        "表格前的说明。\n\n"
        "| 名称 | 内容 | 备注 |\n"
        "| --- | --- | --- |\n"
        "| 指引 | 含有 \\| 分隔符 | |\n"
        "| 操作 | 普通文本 | 完成 |\n\n"
        "表格后的说明。\n",
        encoding="utf-8",
    )
    output = tmp_path / "表格.docx"

    export_docx(source, output)

    document = Document(output)
    assert len(document.tables) == 1
    assert [[cell.text for cell in row.cells] for row in document.tables[0].rows] == [
        ["名称", "内容", "备注"],
        ["指引", "含有 | 分隔符", ""],
        ["操作", "普通文本", "完成"],
    ]
    paragraph_text = [paragraph.text for paragraph in document.paragraphs]
    assert "表格前的说明。" in paragraph_text
    assert "表格后的说明。" in paragraph_text


def test_docx_export_resolves_relative_image_from_source_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_dir = tmp_path / "中文源目录"
    source_dir.mkdir()
    fixture_image = Path(__file__).resolve().parents[1] / "examples/docx_export/assets/交付流程.png"
    image_bytes = fixture_image.read_bytes()
    image_path = source_dir / "图片" / "交付流程.png"
    image_path.parent.mkdir()
    image_path.write_bytes(image_bytes)
    source = source_dir / "相对图片.md"
    source.write_text("![交付流程](图片/交付流程.png)\n", encoding="utf-8")
    unrelated_cwd = tmp_path / "其他工作目录"
    unrelated_cwd.mkdir()
    monkeypatch.chdir(unrelated_cwd)
    output = tmp_path / "相对图片.docx"

    export_docx(source, output)

    assert len(Document(output).inline_shapes) == 1
    with zipfile.ZipFile(output) as archive:
        image_paths = [name for name in archive.namelist() if name.startswith("word/media/")]
        assert len(image_paths) == 1
        assert archive.read(image_paths[0]) == image_bytes


def test_docx_export_combines_table_images_with_headings_lists_and_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_dir = tmp_path / "中文源目录"
    image_path = source_dir / "图片" / "交付 流程.png"
    image_path.parent.mkdir(parents=True)
    fixture_image = Path(__file__).resolve().parents[1] / "examples/docx_export/assets/交付流程.png"
    image_bytes = fixture_image.read_bytes()
    image_path.write_bytes(image_bytes)
    source = source_dir / "组合内容.md"
    link_target = "https://example.org/docx-table"
    source.write_text(
        "# 表格前标题\n\n表格前正文。\n\n- 表格前列表\n\n"
        "| 项目 | 内容 |\n| --- | --- |\n"
        "| 格式 | **加粗内容**与`代码` |\n"
        f"| 链接 | [参考链接]({link_target}) |\n"
        "| 图片 | ![单元格示意图](图片/交付%20流程.png) |\n\n"
        "## 表格后标题\n\n3. 表格后列表\n\n表格后正文。\n",
        encoding="utf-8",
    )
    unrelated_cwd = tmp_path / "其他工作目录"
    unrelated_cwd.mkdir()
    monkeypatch.chdir(unrelated_cwd)
    output = tmp_path / "交付" / "组合内容.docx"

    export_docx(Path("..") / source_dir.name / source.name, output)

    document = Document(output)
    paragraphs = {paragraph.text: paragraph for paragraph in document.paragraphs}
    for text, style in (
        ("表格前标题", "Heading 1"), ("表格后标题", "Heading 2"),
        ("表格前列表", "List Bullet"), ("表格后列表", "List Number"),
    ):
        assert paragraphs[text].style.name == style
    assert paragraphs["表格前列表"]._p.pPr.numPr is not None
    assert paragraphs["表格后列表"]._p.pPr.numPr is not None
    assert len(document.tables) == 1
    table = document.tables[0]
    assert [[cell.text for cell in row.cells] for row in table.rows] == [
        ["项目", "内容"], ["格式", "加粗内容与代码"], ["链接", "参考链接"], ["图片", ""],
    ]
    runs = table.cell(1, 1).paragraphs[0].runs
    assert any(run.text == "加粗内容" and run.bold for run in runs)
    assert any(run.text == "代码" and run.font.name == "Consolas" for run in runs)
    blocks = [
        element for element in document._element.body
        if element.tag in {qn("w:p"), qn("w:tbl")}
    ]
    assert blocks[3].tag == qn("w:tbl")
    assert ["".join(node.text or "" for node in block.iter(qn("w:t"))) for block in blocks] == [
        "表格前标题", "表格前正文。", "表格前列表",
        "项目内容格式加粗内容与代码链接参考链接图片",
        "表格后标题", "表格后列表", "表格后正文。",
    ]
    assert len(document.inline_shapes) == 1
    image = document.inline_shapes[0]
    assert image._inline.docPr.get("descr") == "单元格示意图"
    hyperlink = table.cell(2, 1).paragraphs[0]._p.find(qn("w:hyperlink"))
    assert hyperlink is not None

    with zipfile.ZipFile(output) as archive:
        relationships = ElementTree.fromstring(archive.read("word/_rels/document.xml.rels"))
        assert any(
            relation.get("Id") == hyperlink.get(qn("r:id"))
            and relation.get("Target") == link_target
            and relation.get("TargetMode") == "External"
            for relation in relationships
        )
        image_relations = [
            relation for relation in relationships if relation.get("Type", "").endswith("/image")
        ]
        assert len(image_relations) == 1
        relation = image_relations[0]
        assert relation.get("TargetMode") != "External"
        assert image._inline.find(f".//{qn('a:blip')}").get(qn("r:embed")) == relation.get("Id")
        assert archive.read(f"word/{relation.get('Target')}") == image_bytes

    image_path.unlink()
    table.cell(1, 1).text = "已编辑的中文内容"
    document.save(output)
    reopened = Document(output)
    assert reopened.tables[0].cell(1, 1).text == "已编辑的中文内容"
    assert len(reopened.inline_shapes) == 1


def test_docx_export_reports_missing_image_reference_without_replacing_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "缺图.md"
    original_reference = "assets/missing%20diagram.png"
    source.write_text(f"![缺失图片]({original_reference})\n", encoding="utf-8")
    output = tmp_path / "已有文档.docx"
    existing_content = b"existing output remains intact"
    output.write_bytes(existing_content)
    unrelated_cwd = tmp_path / "其他工作目录"
    unrelated_cwd.mkdir()
    monkeypatch.chdir(unrelated_cwd)

    with pytest.raises(ValueError, match="图片文件不存在") as error:
        export_docx(source, output)

    assert original_reference in str(error.value)
    assert str(source.parent / "assets" / "missing diagram.png") in str(error.value)
    assert output.read_bytes() == existing_content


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
