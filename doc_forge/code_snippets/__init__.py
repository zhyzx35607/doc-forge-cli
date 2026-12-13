"""Synchronize Markdown fenced code blocks with local source files."""

from __future__ import annotations

import difflib
import os
import re
import shlex
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path


_MARKER = re.compile(r"^\s*<!--\s*doc-forge:snippet\b(.*?)-->\s*$")
_FENCE_OPEN = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*?)(\r\n|\n|\r)?$")


class SnippetMarkerError(ValueError):
    """A snippet marker is malformed or is not associated with a fenced block."""


class SnippetSourceError(FileNotFoundError):
    """A source file named by a snippet marker is missing or unreadable."""


@dataclass(frozen=True)
class SnippetStatus:
    """The sync status for one marked code block."""

    source_path: Path
    marker_line: int
    stale: bool


@dataclass(frozen=True)
class SyncPlan:
    """A read-only plan for updating the marked code blocks in a document."""

    markdown_path: Path
    original_text: str
    updated_text: str
    statuses: tuple[SnippetStatus, ...]

    @property
    def stale(self) -> bool:
        """Whether at least one marked block differs from its source file."""
        return any(status.stale for status in self.statuses)

    @property
    def diff(self) -> str:
        """Return the unified diff for this plan."""
        return render_diff(self)


def _read_utf8(path: Path, *, document: Path, line: int | None = None) -> str:
    location = f"{document}:{line}" if line is not None else str(document)
    if not path.is_file():
        raise SnippetSourceError(
            f"代码片段来源文件不存在或不是普通文件，标记位于 {location}：{path}。"
            "请创建该文件或修正标记中的 path。"
        )
    try:
        return path.read_bytes().decode("utf-8")
    except (FileNotFoundError, IsADirectoryError) as error:
        raise SnippetSourceError(
            f"代码片段来源文件不存在或不是普通文件，标记位于 {location}：{path}。"
            "请创建该文件或修正标记中的 path。"
        ) from error
    except UnicodeDecodeError as error:
        raise SnippetSourceError(
            f"代码片段来源文件不是有效的 UTF-8，标记位于 {location}：{path}。"
            "请将源文件保存为 UTF-8 或修正标记中的 path。"
        ) from error


def _marker_path(line_text: str, document: Path, line_number: int) -> str | None:
    match = _MARKER.match(line_text.rstrip("\r\n"))
    if match is None:
        return None
    location = f"{document}:{line_number}"
    try:
        attributes = shlex.split(match.group(1), posix=True)
    except ValueError as error:
        raise SnippetMarkerError(
            f"代码片段标记格式无效，位置在 {location}。请为来源路径加引号，"
            '例如 `<!-- doc-forge:snippet path="../src/example.py" -->`。'
        ) from error
    paths = [attribute[5:] for attribute in attributes if attribute.startswith("path=")]
    if len(paths) != 1 or not paths[0]:
        raise SnippetMarkerError(
            f"代码片段标记位于 {location}，需要且只能有一个非空的 path 属性，"
            '例如 `<!-- doc-forge:snippet path="../src/example.py" -->`。'
        )
    if any(not attribute.startswith("path=") for attribute in attributes):
        raise SnippetMarkerError(
            f"代码片段标记位于 {location}，包含未知属性。"
            '请使用 `<!-- doc-forge:snippet path="../src/example.py" -->`。'
        )
    return paths[0]


def _fence_open(line: str) -> re.Match[str] | None:
    match = _FENCE_OPEN.match(line)
    if match and match.group(2).startswith("`") and "`" in match.group(3):
        return None
    return match


def _fence_close(line: str, marker: str) -> re.Match[str] | None:
    return re.match(
        rf"^( {{0,3}})({re.escape(marker[0])}{{{len(marker)},}})([ \t]*)(\r\n|\n|\r)?$",
        line,
    )


def _find_close(lines: list[str], start: int, marker: str) -> int | None:
    return next(
        (index for index in range(start + 1, len(lines)) if _fence_close(lines[index], marker)),
        None,
    )


def _matching_source_fence_length(source_text: str, marker: str) -> int:
    longest = len(marker)
    for line in source_text.splitlines(keepends=True):
        match = re.match(
            rf"^ {{0,3}}({re.escape(marker[0])}+)[ \t]*(?:\r\n|\n|\r)?$", line
        )
        if match:
            longest = max(longest, len(match.group(1)) + 1)
    return longest


def _updated_block(
    lines: list[str], opening_index: int, closing_index: int, source_text: str
) -> str:
    opening = _fence_open(lines[opening_index])
    closing = _fence_close(lines[closing_index], opening.group(2) if opening else "")
    assert opening is not None and closing is not None

    opening_marker = opening.group(2)
    closing_marker = closing.group(2)
    fence_length = max(
        len(opening_marker),
        len(closing_marker),
        _matching_source_fence_length(source_text, opening_marker),
    )
    newline = opening.group(4) or "\n"
    body = source_text
    if body and not body.endswith(("\n", "\r")):
        body += newline

    updated_opening = (
        opening.group(1)
        + opening_marker[0] * fence_length
        + opening.group(3)
        + (opening.group(4) or "")
    )
    updated_closing = (
        closing.group(1)
        + closing_marker[0] * fence_length
        + closing.group(3)
        + (closing.group(4) or "")
    )
    return updated_opening + body + updated_closing


def plan_sync(markdown_path: Path | str) -> SyncPlan:
    """Read a Markdown document and plan full-file syncs for marked code blocks.

    Put a marker on its own line immediately before a fenced code block. The
    marker's path is resolved relative to the Markdown document.
    """
    document = Path(markdown_path).resolve()
    if not document.is_file():
        raise FileNotFoundError(f"Markdown 文档不存在：{document}")
    try:
        original_text = document.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"Markdown 文档不是有效的 UTF-8 文件：{document}") from error
    lines = original_text.splitlines(keepends=True)
    replacements: list[tuple[int, int, str]] = []
    statuses: list[SnippetStatus] = []

    index = 0
    while index < len(lines):
        marker_path = _marker_path(lines[index], document, index + 1)
        if marker_path is not None:
            marker_line = index + 1
            opening_index = index + 1
            while opening_index < len(lines) and not lines[opening_index].strip():
                opening_index += 1
            opening = _fence_open(lines[opening_index]) if opening_index < len(lines) else None
            if opening is None:
                raise SnippetMarkerError(
                    f"代码片段标记位于 {document}:{marker_line}，后面必须紧跟围栏代码块。"
                    "请添加围栏或修正标记位置。"
                )
            closing_index = _find_close(lines, opening_index, opening.group(2))
            if closing_index is None:
                raise SnippetMarkerError(
                    f"代码片段标记位于 {document}:{marker_line}，对应的代码围栏未闭合。"
                    "请补上匹配的结束围栏。"
                )

            source = (document.parent / marker_path).resolve()
            source_text = _read_utf8(source, document=document, line=marker_line)
            block = _updated_block(lines, opening_index, closing_index, source_text)
            original_block = "".join(lines[opening_index : closing_index + 1])
            replacements.append((opening_index, closing_index + 1, block))
            statuses.append(SnippetStatus(source, marker_line, block != original_block))
            index = closing_index + 1
            continue

        opening = _fence_open(lines[index])
        if opening is not None:
            closing_index = _find_close(lines, index, opening.group(2))
            index = closing_index + 1 if closing_index is not None else len(lines)
        else:
            index += 1

    updated_parts: list[str] = []
    cursor = 0
    for start, end, replacement in replacements:
        updated_parts.extend(("".join(lines[cursor:start]), replacement))
        cursor = end
    updated_parts.append("".join(lines[cursor:]))

    return SyncPlan(document, original_text, "".join(updated_parts), tuple(statuses))


def render_diff(plan: SyncPlan) -> str:
    """Render the document changes in unified-diff format."""
    return "".join(
        difflib.unified_diff(
            plan.original_text.splitlines(keepends=True),
            plan.updated_text.splitlines(keepends=True),
            fromfile=str(plan.markdown_path),
            tofile=f"{plan.markdown_path} (synced)",
        )
    )


def _atomic_write(path: Path, text: str) -> None:
    file_descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(file_descriptor, "w", encoding="utf-8", newline="") as target:
            os.fchmod(target.fileno(), stat.S_IMODE(path.stat().st_mode))
            target.write(text)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary_name, path)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def write_sync(plan: SyncPlan) -> Path:
    """Write a plan after verifying the document and referenced sources are current."""
    try:
        current_document = plan.markdown_path.read_bytes().decode("utf-8")
    except FileNotFoundError as error:
        raise FileNotFoundError(f"Markdown 文档不存在：{plan.markdown_path}") from error
    except UnicodeDecodeError as error:
        raise ValueError(f"Markdown 文档不是有效的 UTF-8 文件：{plan.markdown_path}") from error
    if current_document != plan.original_text:
        raise ValueError(
            f"Markdown 文档在生成同步计划后发生了变化：{plan.markdown_path}。"
            "请重新检查后再写入。"
        )
    current_plan = plan_sync(plan.markdown_path)
    if current_plan.updated_text != plan.updated_text:
        raise ValueError(
            f"{plan.markdown_path} 的代码片段来源文件在生成同步计划后发生了变化。"
            "请重新检查后再写入。"
        )
    if plan.stale:
        _atomic_write(plan.markdown_path, plan.updated_text)
    return plan.markdown_path


__all__ = [
    "SnippetMarkerError",
    "SnippetSourceError",
    "SnippetStatus",
    "SyncPlan",
    "plan_sync",
    "render_diff",
    "write_sync",
]
