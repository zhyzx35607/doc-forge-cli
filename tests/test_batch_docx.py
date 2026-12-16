from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from docx import Document

from doc_forge.batch_docx import convert_directory


def test_docx_batch_cli_converts_recursive_markdown_and_registers_command(
    tmp_path: Path,
) -> None:
    source = tmp_path / "文档"
    nested_source = source / "章节" / "安装.md"
    nested_source.parent.mkdir(parents=True)
    nested_source.write_text("# 安装指南\n\n可编辑的正文内容。\n", encoding="utf-8")
    (source / "概览.markdown").write_text("# 项目概览\n\n首篇文档。\n", encoding="utf-8")
    (source / "忽略.txt").write_text("不是 Markdown", encoding="utf-8")
    output = tmp_path / "Word 输出"

    help_result = subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "docx-batch", "--help"],
        text=True,
        capture_output=True,
        check=False,
    )
    assert help_result.returncode == 0, help_result.stderr
    assert "docx-batch" in help_result.stdout

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "docx-batch",
            str(source),
            "--out",
            str(output),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert {
        path.relative_to(output).as_posix() for path in output.rglob("*.docx")
    } == {"章节/安装.docx", "概览.docx"}
    installed = Document(output / "章节" / "安装.docx")
    assert installed.paragraphs[0].text == "安装指南"
    assert any(paragraph.text == "可编辑的正文内容。" for paragraph in installed.paragraphs)
    assert Document(output / "概览.docx").paragraphs[0].text == "项目概览"


def test_convert_directory_reports_bad_document_and_continues(tmp_path: Path) -> None:
    source = tmp_path / "输入"
    source.mkdir()
    good_source = source / "可用.md"
    good_source.write_text("# 可用文档\n\n正文保留。\n", encoding="utf-8")
    bad_source = source / "00-图片缺失.md"
    bad_source.write_text("# 图片文档\n\n![缺失图片](missing.png)\n", encoding="utf-8")
    output = tmp_path / "输出"

    converted, errors = convert_directory(source, output)

    assert [path.relative_to(output) for path in converted] == [Path("可用.docx")]
    assert any(path == bad_source and message for path, message in errors)
    assert Document(output / "可用.docx").paragraphs[0].text == "可用文档"
    assert not (output / "00-图片缺失.docx").exists()


def test_docx_batch_cli_rejects_missing_source_directory(tmp_path: Path) -> None:
    source = tmp_path / "missing"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "docx-batch",
            str(source),
            "--out",
            str(tmp_path / "输出"),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert "missing" in result.stderr


def test_docx_batch_cli_reports_partial_failure_and_keeps_successful_output(
    tmp_path: Path,
) -> None:
    source = tmp_path / "输入"
    source.mkdir()
    (source / "可用.md").write_text("# 可用文档\n", encoding="utf-8")
    (source / "00-图片缺失.md").write_text(
        "# 图片文档\n\n![缺失图片](missing.png)\n", encoding="utf-8"
    )
    output = tmp_path / "输出"

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "docx-batch",
            str(source),
            "--out",
            str(output),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 1
    assert "成功 1 个，失败 1 个" in result.stdout
    assert "00-图片缺失.md" in result.stdout
    assert Document(output / "可用.docx").paragraphs[0].text == "可用文档"
    assert not (output / "00-图片缺失.docx").exists()
