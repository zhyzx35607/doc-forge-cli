from __future__ import annotations

from pathlib import Path

from docx import Document
import pytest

from doc_forge.docx_export import export_docx


@pytest.fixture
def markdown_source(tmp_path: Path) -> Path:
    source = tmp_path / "输入.md"
    source.write_text("# 标题\n\n可编辑的新正文。\n", encoding="utf-8")
    return source


def test_docx_replaces_existing_output_with_editable_document(
    tmp_path: Path, markdown_source: Path,
) -> None:
    original_source = markdown_source.read_bytes()
    output = tmp_path / "导出.docx"
    output.write_bytes(b"old output")

    result = export_docx(markdown_source, output)

    assert result == output.resolve()
    document = Document(output)
    assert [paragraph.text for paragraph in document.paragraphs] == [
        "标题", "可编辑的新正文。",
    ]
    document.paragraphs[1].text = "继续编辑后的正文。"
    document.save(output)
    assert Document(output).paragraphs[1].text == "继续编辑后的正文。"
    assert markdown_source.read_bytes() == original_source


def test_docx_rejects_invalid_utf8_without_changing_source_or_output(
    tmp_path: Path,
) -> None:
    source = tmp_path / "非UTF8.md"
    original_source = b"# heading\n\n\xff"
    source.write_bytes(original_source)
    output = tmp_path / "保留.docx"
    output.write_bytes(b"existing output")

    with pytest.raises(ValueError, match="不是有效的 UTF-8 编码") as error:
        export_docx(source, output)

    assert str(source) in str(error.value)
    assert source.read_bytes() == original_source
    assert output.read_bytes() == b"existing output"


def test_docx_rejects_source_directory_without_changing_existing_files(
    tmp_path: Path,
) -> None:
    source = tmp_path / "输入目录.md"
    source.mkdir()
    child = source / "保留.txt"
    child.write_bytes(b"source directory content")
    output = tmp_path / "保留.docx"
    output.write_bytes(b"existing output")

    with pytest.raises(ValueError, match="Markdown 文件不存在或不是普通文件") as error:
        export_docx(source, output)

    assert str(source) in str(error.value)
    assert source.is_dir() and list(source.iterdir()) == [child]
    assert child.read_bytes() == b"source directory content"
    assert output.read_bytes() == b"existing output"


def test_docx_rejects_output_directory_without_changing_source_or_directory(
    tmp_path: Path, markdown_source: Path,
) -> None:
    original_source = markdown_source.read_bytes()
    output = tmp_path / "导出目录.docx"
    output.mkdir()
    child = output / "保留.txt"
    child.write_bytes(b"output directory content")

    with pytest.raises(ValueError, match="DOCX 输出路径必须是普通文件") as error:
        export_docx(markdown_source, output)

    assert str(output) in str(error.value)
    assert markdown_source.read_bytes() == original_source
    assert output.is_dir() and list(output.iterdir()) == [child]
    assert child.read_bytes() == b"output directory content"


def test_docx_reports_blocked_output_parent_without_changing_existing_files(
    tmp_path: Path, markdown_source: Path,
) -> None:
    original_source = markdown_source.read_bytes()
    blocker = tmp_path / "已被文件占用"
    blocker.write_bytes(b"existing parent file")
    output = blocker / "子目录" / "导出.docx"

    with pytest.raises(ValueError, match="无法创建 DOCX 输出目录") as error:
        export_docx(markdown_source, output)

    assert str(output.parent) in str(error.value)
    assert markdown_source.read_bytes() == original_source
    assert blocker.read_bytes() == b"existing parent file"
    assert not output.exists()


def test_docx_rejects_hardlinked_output_without_overwriting_markdown(
    tmp_path: Path, markdown_source: Path,
) -> None:
    original_source = markdown_source.read_bytes()
    output = tmp_path / "同一文件.docx"
    output.hardlink_to(markdown_source)

    with pytest.raises(ValueError, match="不能覆盖 Markdown 源文件"):
        export_docx(markdown_source, output)

    assert markdown_source.samefile(output)
    assert markdown_source.read_bytes() == original_source
    assert output.read_bytes() == original_source
