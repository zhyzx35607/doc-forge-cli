#!/usr/bin/env python3
"""通过真实 CLI 将临时 Markdown 导出为 DOCX，并检查主要结构。"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn


ROOT = Path(__file__).resolve().parents[1]
LINK_TARGET = "https://example.org/docforge-smoke"
DOCUMENT_TITLE = "Markdown DOCX 烟测"


def _cli_executable() -> str:
    executable = shutil.which("doc-forge", path=str(Path(sys.executable).parent))
    return executable or sys.executable


def _cli_command(*arguments: str) -> list[str]:
    executable = _cli_executable()
    if Path(executable).name == "doc-forge":
        return [executable, *arguments]
    return [executable, "-m", "doc_forge.cli", *arguments]


def _run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    command = _cli_command(*arguments)
    print(f"$ {shlex.join(command)}", flush=True)
    result = subprocess.run(
        command,
        cwd=ROOT,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    if result.stdout:
        print(result.stdout, end="", flush=True)
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr, flush=True)
    print(f"[exit {result.returncode}]", flush=True)
    return result


def _require_success(result: subprocess.CompletedProcess[str]) -> None:
    if result.returncode:
        raise RuntimeError(
            f"DOCX CLI 失败，退出码 {result.returncode}:\n"
            f"{result.stdout}{result.stderr}"
        )


def _check_path_error(
    result: subprocess.CompletedProcess[str], expected_message: str,
) -> None:
    if result.returncode != 2:
        raise AssertionError(
            f"无效路径应返回退出码 2，实际为 {result.returncode}:\n"
            f"{result.stdout}{result.stderr}"
        )
    if expected_message not in result.stderr:
        raise AssertionError(f"无效路径没有返回预期的中文错误提示：{expected_message}")
    if "Traceback" in result.stdout + result.stderr:
        raise AssertionError("无效路径不应输出 Python traceback")


def _check_external_link(document: Document) -> None:
    external_links = {
        relation.rId: relation.target_ref
        for relation in document.part.rels.values()
        if relation.reltype.endswith("/hyperlink") and relation.is_external
    }
    for paragraph in document.paragraphs:
        for hyperlink in paragraph._p.iter(qn("w:hyperlink")):
            text = "".join(node.text or "" for node in hyperlink.iter(qn("w:t")))
            if (
                text == "外部链接"
                and external_links.get(hyperlink.get(qn("r:id"))) == LINK_TARGET
            ):
                return
    raise AssertionError("DOCX 外部链接文本或目标不匹配")


def _check_code_block(document: Document) -> None:
    for paragraph in document.paragraphs:
        if paragraph.text != "print('可编辑代码')":
            continue
        shading = paragraph._p.pPr.find(qn("w:shd")) if paragraph._p.pPr is not None else None
        if shading is None or shading.get(qn("w:fill")) != "F2F4F7":
            raise AssertionError("DOCX 代码块缺少预期的浅色背景")
        if not paragraph.runs or paragraph.runs[0].font.name != "Consolas":
            raise AssertionError("DOCX 代码块没有使用等宽字体")
        return
    raise AssertionError("DOCX 代码块内容缺失")


def _check_document(output: Path) -> None:
    if not output.is_file():
        raise AssertionError("DOCX CLI 没有生成输出文件")

    document = Document(output)
    paragraphs = {paragraph.text: paragraph for paragraph in document.paragraphs}
    if document.core_properties.title != DOCUMENT_TITLE:
        raise AssertionError("DOCX 文档属性标题不匹配")
    for text, style in (("主标题", "Heading 1"), ("章节标题", "Heading 2")):
        paragraph = paragraphs.get(text)
        if paragraph is None or paragraph.style.name != style:
            raise AssertionError(f"DOCX 标题内容或样式不匹配：{text}")
    if "这是可继续编辑的正文。" not in paragraphs:
        raise AssertionError("DOCX 普通段落内容缺失")

    for text, style in (("无序列表项", "List Bullet"), ("有序列表项", "List Number")):
        paragraph = paragraphs.get(text)
        if paragraph is None or paragraph.style.name != style:
            raise AssertionError(f"DOCX 列表内容或样式不匹配：{text}")
        if paragraph._p.pPr is None or paragraph._p.pPr.numPr is None:
            raise AssertionError(f"DOCX 列表缺少编号属性：{text}")

    _check_external_link(document)
    _check_code_block(document)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="doc-forge-markdown-docx-smoke-") as temporary:
        scratch = Path(temporary)
        source = scratch / "输入.md"
        output = scratch / "导出" / "结果.docx"
        source.write_text(
            "# 主标题\n\n"
            "## 章节标题\n\n"
            "这是可继续编辑的正文。\n\n"
            "- 无序列表项\n\n"
            "1. 有序列表项\n\n"
            f"[外部链接]({LINK_TARGET})\n\n"
            "```python\n"
            "print('可编辑代码')\n"
            "```\n",
            encoding="utf-8",
        )

        result = _run_cli(
            "docx",
            str(source),
            "--output",
            str(output),
            "--title",
            DOCUMENT_TITLE,
        )
        _require_success(result)
        _check_document(output)

        blocked_parent = scratch / "blocked-output"
        blocked_parent.write_bytes(b"existing file must remain intact\n")
        original_files = {
            path: path.read_bytes() for path in (source, output, blocked_parent)
        }
        missing = scratch / "missing.md"
        missing_output = scratch / "invalid.docx"
        invalid = _run_cli(
            "docx",
            str(missing),
            "--output",
            str(missing_output),
        )
        _check_path_error(invalid, "错误：Markdown 文件不存在或不是普通文件：")
        if missing_output.exists():
            raise AssertionError("无效输入不应生成 DOCX 文件")

        invalid_output = _run_cli(
            "docx",
            str(source),
            "--output",
            str(blocked_parent / "result.docx"),
        )
        _check_path_error(invalid_output, "错误：无法创建 DOCX 输出目录，请检查路径和写入权限：")
        for path, original_content in original_files.items():
            if not path.is_file() or path.read_bytes() != original_content:
                raise AssertionError(f"无效路径不应更改已有文件：{path}")

        print("PASS Markdown CLI 导出 DOCX 的标题、列表、链接、代码块和中文错误提示")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Markdown DOCX 导出烟测失败：{error}", file=sys.stderr)
        raise SystemExit(1) from error
