"""Export Markdown pipe tables as UTF-8 CSV files."""

from __future__ import annotations

import csv
import html
import re
from dataclasses import dataclass
from pathlib import Path

from markdown_it import MarkdownIt
from markdown_it.token import Token

_MARKDOWN_SUFFIXES = {".md", ".markdown", ".mdown"}
_INVALID_FILENAME_CHARACTERS = re.compile(r'[\x00-\x1f<>:"/\\|?*]')
_WHITESPACE = re.compile(r"\s+")
_HTML_TAG = re.compile(r"<[^>]*>")
_HTML_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)


@dataclass(frozen=True)
class _Table:
    number: int
    title: str | None
    rows: list[list[str]]


def _inline_text(tokens: list[Token] | None) -> str:
    parts: list[str] = []
    for token in tokens or []:
        if token.type in {"text", "code_inline"}:
            parts.append(token.content)
        elif token.type in {"softbreak", "hardbreak"}:
            parts.append("\n")
        elif token.type == "html_inline":
            text = _HTML_BREAK.sub("\n", token.content)
            parts.append(_HTML_TAG.sub("", html.unescape(text)))
        elif token.type == "image":
            if token.children:
                parts.append(_inline_text(token.children))
            else:
                parts.append(str(token.attrGet("alt") or ""))
    return "".join(parts)


def _extract_tables(markdown: str) -> list[_Table]:
    parser = MarkdownIt("default", {"html": True})
    heading_stack: list[tuple[int, str]] = []
    pending_heading_level: int | None = None
    tables: list[_Table] = []
    table_rows: list[list[str]] | None = None
    row: list[str] | None = None
    cell_parts: list[str] | None = None
    title: str | None = None

    for token in parser.parse(markdown):
        if token.type == "heading_open":
            level = int(token.tag[1:])
            heading_stack = [entry for entry in heading_stack if entry[0] < level]
            pending_heading_level = level
        elif token.type == "inline" and pending_heading_level is not None:
            heading_stack.append((pending_heading_level, _inline_text(token.children).strip()))
            pending_heading_level = None
        elif token.type == "table_open":
            table_rows = []
            title = heading_stack[-1][1] if heading_stack and heading_stack[-1][1] else None
        elif token.type == "tr_open" and table_rows is not None:
            row = []
        elif token.type in {"th_open", "td_open"} and row is not None:
            cell_parts = []
        elif token.type == "inline" and cell_parts is not None:
            cell_parts.append(_inline_text(token.children))
        elif token.type in {"th_close", "td_close"} and row is not None and cell_parts is not None:
            row.append("".join(cell_parts))
            cell_parts = None
        elif token.type == "tr_close" and table_rows is not None and row is not None:
            table_rows.append(row)
            row = None
        elif token.type == "table_close" and table_rows is not None:
            tables.append(_Table(len(tables) + 1, title, table_rows))
            table_rows = None
            title = None

    return tables


def _markdown_files(source: Path) -> tuple[list[Path], Path | None]:
    if source.is_file():
        if source.suffix.lower() not in _MARKDOWN_SUFFIXES:
            raise ValueError(f"输入文件不是 Markdown 文档：{source}")
        return [source], None
    if not source.is_dir():
        raise ValueError(f"输入路径不存在或不是文件夹：{source}")

    files = sorted(
        (
            path
            for path in source.rglob("*")
            if path.is_file() and path.suffix.lower() in _MARKDOWN_SUFFIXES
        ),
        key=lambda path: path.relative_to(source).as_posix().casefold(),
    )
    return files, source


def _matches(table: _Table, selectors: list[str]) -> bool:
    for selector in selectors:
        if selector.isdecimal():
            if table.number == int(selector):
                return True
        elif selector == table.title:
            return True
    return not selectors


def _filename_part(value: str) -> str:
    cleaned = _INVALID_FILENAME_CHARACTERS.sub("-", value)
    cleaned = _WHITESPACE.sub("-", cleaned).strip(" .-_-")
    return cleaned or "表格"


def _source_prefix(source: Path, root: Path | None) -> str:
    if root is None:
        return _filename_part(source.stem)
    relative = source.relative_to(root).with_suffix("")
    return "-".join(_filename_part(part) for part in relative.parts)


def _output_path(
    output: Path,
    source_prefix: str,
    table: _Table,
    used_names: set[str],
) -> Path:
    title = table.title or f"表格-{table.number}"
    base_name = f"{source_prefix}-{_filename_part(title)}"
    name = base_name
    duplicate_number = 2
    while f"{name}.csv".casefold() in used_names:
        name = f"{base_name}-{duplicate_number}"
        duplicate_number += 1
    used_names.add(f"{name}.csv".casefold())
    return output / f"{name}.csv"


def export_tables(
    source: Path,
    output: Path,
    selectors: list[str] | None = None,
) -> list[Path]:
    """Export selected Markdown tables from one file or a directory tree."""
    source = source.resolve()
    output = output.resolve()
    selectors = selectors or []
    sources, root = _markdown_files(source)
    if not sources:
        raise ValueError(f"文件夹中没有 Markdown 文档：{source}")

    exported: list[Path] = []
    used_names: set[str] = set()
    for markdown_path in sources:
        markdown = markdown_path.read_text(encoding="utf-8-sig")
        tables = _extract_tables(markdown)
        prefix = _source_prefix(markdown_path, root)
        for table in tables:
            if not _matches(table, selectors):
                continue
            destination = _output_path(output, prefix, table, used_names)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("w", encoding="utf-8", newline="") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerows(table.rows)
            exported.append(destination)

    if selectors and not exported:
        requested = "、".join(selectors)
        raise ValueError(f"没有找到匹配的表格：{requested}")
    return exported


__all__ = ["export_tables"]
