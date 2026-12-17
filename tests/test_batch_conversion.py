from __future__ import annotations

import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from doc_forge.batch_conversion import convert_directory
from doc_forge.cli import _convert_batch


@pytest.mark.parametrize(
    ("format", "module_name", "expected_suffix", "returns_warnings"),
    [
        ("docx", "doc_forge.docx_export", ".docx", False),
        ("html", "doc_forge.html_export", ".html", False),
        ("pdf", "doc_forge.pdf_export", ".pdf", True),
        ("epub", "doc_forge.epub_export", ".epub", True),
    ],
)
def test_convert_directory_dispatches_formats_and_preserves_relative_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    format: str,
    module_name: str,
    expected_suffix: str,
    returns_warnings: bool,
) -> None:
    source = tmp_path / "输入"
    markdown = source / "章节" / "快速开始.MDOWN"
    markdown.parent.mkdir(parents=True)
    markdown.write_text("# 快速开始\n", encoding="utf-8")
    output = tmp_path / "输出"
    calls: list[tuple[Path, Path]] = []

    def fake_export(source_path: Path, output_path: Path):
        calls.append((source_path, output_path))
        return (output_path, ["export warning"]) if returns_warnings else output_path

    exporter_module = importlib.import_module(module_name)
    export_name = {
        "docx": "export_docx",
        "html": "export_html",
        "pdf": "export_pdf",
        "epub": "export_epub",
    }[format]
    monkeypatch.setattr(exporter_module, export_name, fake_export)

    converted, errors, warnings = convert_directory(source, output, format)

    expected_output = output / "章节" / f"快速开始{expected_suffix}"
    assert converted == [expected_output]
    assert errors == []
    assert warnings == (
        [(markdown.resolve(), "export warning")] if returns_warnings else []
    )
    assert calls == [(markdown.resolve(), expected_output.resolve())]


def test_convert_directory_continues_after_a_document_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "输入"
    source.mkdir()
    failed_source = source / "01-fails.md"
    successful_source = source / "02-succeeds.md"
    failed_source.write_text("# Fails\n", encoding="utf-8")
    successful_source.write_text("# Succeeds\n", encoding="utf-8")
    output = tmp_path / "输出"
    calls: list[Path] = []

    def fake_export(source_path: Path, output_path: Path) -> Path:
        calls.append(source_path)
        if source_path == failed_source.resolve():
            raise ValueError("invalid image")
        return output_path

    exporter_module = importlib.import_module("doc_forge.docx_export")
    monkeypatch.setattr(exporter_module, "export_docx", fake_export)

    converted, errors, warnings = convert_directory(source, output, "docx")

    assert calls == [failed_source.resolve(), successful_source.resolve()]
    assert converted == [output / "02-succeeds.docx"]
    assert errors == [(failed_source.resolve(), "invalid image")]
    assert warnings == []


def test_convert_directory_reports_unsupported_documents_and_converts_markdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "输入"
    source.mkdir()
    docx_source = source / "01-reference.docx"
    pdf_source = source / "02-appendix.pdf"
    markdown_source = source / "03-guide.md"
    nested_markdown_source = source / "章节" / "04-follow-up.markdown"
    image_source = source / "封面.png"
    for path in (
        docx_source,
        pdf_source,
        markdown_source,
        nested_markdown_source,
        image_source,
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"input")
    output = tmp_path / "输出"
    calls: list[Path] = []

    def fake_export(source_path: Path, output_path: Path) -> Path:
        calls.append(source_path)
        return output_path

    exporter_module = importlib.import_module("doc_forge.docx_export")
    monkeypatch.setattr(exporter_module, "export_docx", fake_export)

    converted, errors, warnings = convert_directory(source, output, "docx")

    assert calls == [markdown_source.resolve(), nested_markdown_source.resolve()]
    assert converted == [
        output / "03-guide.docx",
        output / "章节" / "04-follow-up.docx",
    ]
    assert [source_path for source_path, _ in errors] == [
        docx_source.resolve(),
        pdf_source.resolve(),
    ]
    assert all(message.startswith("不支持的输入文档格式") for _, message in errors)
    assert warnings == []


def test_convert_directory_ignores_markdown_already_inside_output_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "输入"
    source.mkdir()
    markdown_source = source / "guide.md"
    markdown_source.write_text("# Guide\n", encoding="utf-8")
    output = source / "generated"
    previous_output_source = output / "previous-run.md"
    previous_output_source.parent.mkdir()
    previous_output_source.write_text("# Previous run\n", encoding="utf-8")
    calls: list[Path] = []

    def fake_export(source_path: Path, output_path: Path) -> Path:
        calls.append(source_path)
        return output_path

    exporter_module = importlib.import_module("doc_forge.docx_export")
    monkeypatch.setattr(exporter_module, "export_docx", fake_export)

    converted, errors, warnings = convert_directory(source, output, "docx")

    assert calls == [markdown_source.resolve()]
    assert converted == [output / "guide.docx"]
    assert errors == []
    assert warnings == []


def test_convert_directory_does_not_prune_source_when_output_is_its_ancestor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "输入"
    source.mkdir()
    markdown_source = source / "guide.md"
    markdown_source.write_text("# Guide\n", encoding="utf-8")
    calls: list[Path] = []

    def fake_export(source_path: Path, output_path: Path) -> Path:
        calls.append(source_path)
        return output_path

    exporter_module = importlib.import_module("doc_forge.docx_export")
    monkeypatch.setattr(exporter_module, "export_docx", fake_export)

    converted, errors, warnings = convert_directory(source, tmp_path, "docx")

    assert calls == [markdown_source.resolve()]
    assert converted == [tmp_path / "guide.docx"]
    assert errors == []
    assert warnings == []


def test_convert_directory_does_not_overwrite_a_source_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "输入"
    source.mkdir()
    markdown_source = source / "guide.md"
    markdown_source.write_text("# Guide\n", encoding="utf-8")
    existing_target = source / "guide.docx"
    original_content = b"existing document"
    existing_target.write_bytes(original_content)
    calls: list[Path] = []

    def fake_export(source_path: Path, output_path: Path) -> Path:
        calls.append(source_path)
        return output_path

    exporter_module = importlib.import_module("doc_forge.docx_export")
    monkeypatch.setattr(exporter_module, "export_docx", fake_export)

    converted, errors, warnings = convert_directory(source, source, "docx")

    assert calls == []
    assert converted == []
    assert errors == [
        (
            existing_target.resolve(),
            "不支持的输入文档格式 '.docx'；目前只支持 Markdown。",
        ),
        (
            markdown_source.resolve(),
            f"DOCX output would overwrite a source file: {existing_target.resolve()}",
        ),
    ]
    assert existing_target.read_bytes() == original_content
    assert warnings == []


def test_convert_directory_replaces_previous_output_in_nested_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "输入"
    source.mkdir()
    markdown_source = source / "guide.md"
    markdown_source.write_text("# Guide\n", encoding="utf-8")
    output = source / "输出"
    existing_target = output / "guide.docx"
    existing_target.parent.mkdir()
    original_content = b"existing output"
    existing_target.write_bytes(original_content)
    previous_markdown = output / "previous-run.md"
    previous_markdown.write_text("# Previous run\n", encoding="utf-8")
    calls: list[Path] = []

    def fake_export(source_path: Path, output_path: Path) -> Path:
        calls.append(source_path)
        output_path.write_bytes(b"fresh output")
        return output_path

    exporter_module = importlib.import_module("doc_forge.docx_export")
    monkeypatch.setattr(exporter_module, "export_docx", fake_export)

    converted, errors, warnings = convert_directory(source, output, "docx")

    assert calls == [markdown_source.resolve()]
    assert converted == [existing_target]
    assert errors == []
    assert existing_target.read_bytes() != original_content
    assert previous_markdown.read_text(encoding="utf-8") == "# Previous run\n"
    assert warnings == []


def test_convert_directory_reserves_colliding_output_after_export_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "输入"
    source.mkdir()
    first_source = source / "guide.markdown"
    second_source = source / "guide.md"
    first_source.write_text("# First\n", encoding="utf-8")
    second_source.write_text("# Second\n", encoding="utf-8")
    output = tmp_path / "输出"
    calls: list[Path] = []

    def fake_export(source_path: Path, output_path: Path) -> Path:
        calls.append(source_path)
        output_path.write_text("partial output", encoding="utf-8")
        raise ValueError("export failed after creating output")

    exporter_module = importlib.import_module("doc_forge.docx_export")
    monkeypatch.setattr(exporter_module, "export_docx", fake_export)

    converted, errors, warnings = convert_directory(source, output, "docx")

    assert calls == [first_source.resolve()]
    assert converted == []
    assert errors == [
        (first_source.resolve(), "export failed after creating output"),
        (second_source.resolve(), f"DOCX output path collision: {output / 'guide.docx'}"),
    ]
    assert warnings == []


def test_convert_directory_rejects_unknown_format_and_missing_source(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="Unsupported output format"):
        convert_directory(tmp_path, tmp_path / "输出", "rtf")

    with pytest.raises(ValueError, match="does not exist"):
        convert_directory(tmp_path / "missing", tmp_path / "输出", "docx")


def test_convert_batch_cli_reports_export_warnings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "输入"
    source.mkdir()
    markdown = source / "guide.md"
    markdown.write_text("# Guide\n", encoding="utf-8")
    output = tmp_path / "输出"
    exporter_module = importlib.import_module("doc_forge.pdf_export")

    def fake_export(source_path: Path, output_path: Path):
        assert source_path == markdown.resolve()
        return output_path, ["font fallback in use"]

    monkeypatch.setattr(exporter_module, "export_pdf", fake_export)

    result = _convert_batch(SimpleNamespace(source=source, out=output, format="pdf"))

    assert result == 0
    assert "警告：guide.md：font fallback in use" in capsys.readouterr().out
