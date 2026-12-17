"""Compare local documents paragraph by paragraph."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from docx import Document


ChangeKind = Literal["added", "removed", "modified"]
_SUPPORTED_SUFFIXES = {".md", ".markdown", ".txt", ".docx"}


@dataclass(frozen=True)
class DocumentChange:
    """A paragraph that was added, removed, or modified."""

    kind: ChangeKind
    old_text: str | None
    new_text: str | None


@dataclass(frozen=True)
class DocumentDiffReport:
    """Paragraph changes and the source files that were compared."""

    old_path: Path
    new_path: Path
    changes: list[DocumentChange]

    @property
    def old_file(self) -> Path:
        return self.old_path

    @property
    def new_file(self) -> Path:
        return self.new_path


def _validate_path(path: Path) -> None:
    if not path.exists():
        raise ValueError(f"文件不存在：{path}")
    if not path.is_file():
        raise ValueError(f"路径不是文件：{path}")
    if path.suffix.lower() not in _SUPPORTED_SUFFIXES:
        supported = ", ".join(sorted(_SUPPORTED_SUFFIXES))
        raise ValueError(f"不支持的文件类型：{path}（支持：{supported}）")


def _read_paragraphs(path: Path) -> list[str]:
    _validate_path(path)
    if path.suffix.lower() == ".docx":
        try:
            return [paragraph.text.strip() for paragraph in Document(path).paragraphs if paragraph.text.strip()]
        except Exception as exc:
            raise ValueError(f"无法解析 DOCX 文档：{path}（{exc}）") from exc

    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"文本文件不是有效的 UTF-8 编码：{path}") from exc
    except OSError as exc:
        raise ValueError(f"无法读取文件：{path}（{exc}）") from exc

    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return [paragraph.strip() for paragraph in re.split(r"\n[ \t]*\n+", normalized) if paragraph.strip()]


def compare_documents(old: Path, new: Path) -> DocumentDiffReport:
    """Compare two local Markdown, text, or DOCX documents by paragraph."""
    old_path = Path(old)
    new_path = Path(new)
    old_paragraphs = _read_paragraphs(old_path)
    new_paragraphs = _read_paragraphs(new_path)
    changes: list[DocumentChange] = []

    matcher = difflib.SequenceMatcher(None, old_paragraphs, new_paragraphs, autojunk=False)
    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if tag == "equal":
            continue
        if tag == "delete":
            changes.extend(
                DocumentChange("removed", paragraph, None)
                for paragraph in old_paragraphs[old_start:old_end]
            )
            continue
        if tag == "insert":
            changes.extend(
                DocumentChange("added", None, paragraph)
                for paragraph in new_paragraphs[new_start:new_end]
            )
            continue

        old_replacements = old_paragraphs[old_start:old_end]
        new_replacements = new_paragraphs[new_start:new_end]
        paired_count = min(len(old_replacements), len(new_replacements))
        changes.extend(
            DocumentChange("modified", old_replacements[index], new_replacements[index])
            for index in range(paired_count)
        )
        changes.extend(
            DocumentChange("removed", paragraph, None)
            for paragraph in old_replacements[paired_count:]
        )
        changes.extend(
            DocumentChange("added", None, paragraph)
            for paragraph in new_replacements[paired_count:]
        )

    return DocumentDiffReport(old_path, new_path, changes)


def render_terminal(report: DocumentDiffReport) -> str:
    """Render a Chinese terminal report with the source of each difference."""
    lines = [
        "文档差异报告",
        f"旧文件：{report.old_path}",
        f"新文件：{report.new_path}",
    ]
    if not report.changes:
        lines.append("内容相同：未发现段落差异。")
        return "\n".join(lines)

    lines.append(f"共发现 {len(report.changes)} 处段落差异。")
    labels: dict[ChangeKind, str] = {
        "added": "新增段落",
        "removed": "删除段落",
        "modified": "修改段落",
    }
    for change in report.changes:
        lines.append("")
        lines.append(f"【{labels[change.kind]}】")
        if change.kind == "added":
            lines.extend((f"来源：新文件 {report.new_path}", f"新增内容：{change.new_text or ''}"))
        elif change.kind == "removed":
            lines.extend((f"来源：旧文件 {report.old_path}", f"删除内容：{change.old_text or ''}"))
        else:
            lines.extend(
                (
                    f"旧文来源：{report.old_path}",
                    f"修改前内容：{change.old_text or ''}",
                    f"新文来源：{report.new_path}",
                    f"修改后内容：{change.new_text or ''}",
                )
            )
    return "\n".join(lines)


def _markdown_code_block(text: str) -> list[str]:
    longest_fence = max(
        (len(match.group()) for match in re.finditer(r"`+", text)),
        default=0,
    )
    fence = "`" * max(3, longest_fence + 1)
    return [fence, text, fence]


def render_markdown(report: DocumentDiffReport) -> str:
    """Render a shareable Chinese Markdown report with source paths."""
    lines = [
        "# 文档差异报告",
        "",
        f"- 旧文件：`{report.old_path}`",
        f"- 新文件：`{report.new_path}`",
        "",
    ]
    if not report.changes:
        lines.extend(("内容相同：未发现段落差异。", ""))
        return "\n".join(lines)

    lines.extend((f"共发现 **{len(report.changes)}** 处段落差异。", ""))
    labels: dict[ChangeKind, str] = {
        "added": "新增段落",
        "removed": "删除段落",
        "modified": "修改段落",
    }
    for change in report.changes:
        lines.extend((f"## {labels[change.kind]}", ""))
        if change.kind == "added":
            lines.extend((f"来源：新文件 `{report.new_path}`", ""))
            lines.extend(_markdown_code_block(f"新增内容：{change.new_text or ''}"))
        elif change.kind == "removed":
            lines.extend((f"来源：旧文件 `{report.old_path}`", ""))
            lines.extend(_markdown_code_block(f"删除内容：{change.old_text or ''}"))
        else:
            lines.extend((f"旧文来源：`{report.old_path}`", ""))
            lines.extend(_markdown_code_block(f"修改前内容：{change.old_text or ''}"))
            lines.extend(("", f"新文来源：`{report.new_path}`", ""))
            lines.extend(_markdown_code_block(f"修改后内容：{change.new_text or ''}"))
        lines.append("")
    return "\n".join(lines)


__all__ = [
    "ChangeKind",
    "DocumentChange",
    "DocumentDiffReport",
    "compare_documents",
    "render_markdown",
    "render_terminal",
]
