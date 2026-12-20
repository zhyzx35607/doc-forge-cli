"""Generate Markdown tables of contents from document headings."""

from __future__ import annotations

from collections.abc import Iterable
from html import unescape
import re
import unicodedata

from doc_forge.render import _inline_text, _make_markdown, _set_heading_ids

_TOC_START = "<!-- doc-forge:toc:start -->"
_TOC_END = "<!-- doc-forge:toc:end -->"
TOC_START = _TOC_START
TOC_END = _TOC_END

_FENCE_OPEN = re.compile(r"^[ \t]{0,3}(?P<fence>`{3,}|~{3,})(?P<info>.*)$")
_FENCE_CLOSE = re.compile(r"^[ \t]{0,3}(?P<fence>`{3,}|~{3,})[ \t]*$")


def _line_parts(markdown: str) -> Iterable[tuple[int, int, str, str]]:
    offset = 0
    for raw_line in markdown.splitlines(keepends=True):
        if raw_line.endswith("\r\n"):
            line, newline = raw_line[:-2], "\r\n"
        elif raw_line.endswith(("\n", "\r")):
            line, newline = raw_line[:-1], raw_line[-1]
        else:
            line, newline = raw_line, ""
        end = offset + len(raw_line)
        yield offset, end, line, newline
        offset = end


def _managed_marker_span(markdown: str) -> tuple[int, int, str] | None:
    markers: list[tuple[str, int, int, str]] = []
    fence_character: str | None = None
    fence_length = 0

    for start, end, line, newline in _line_parts(markdown):
        if fence_character is not None:
            closing = _FENCE_CLOSE.match(line)
            if (
                closing is not None
                and closing.group("fence")[0] == fence_character
                and len(closing.group("fence")) >= fence_length
            ):
                fence_character = None
                fence_length = 0
            continue

        opening = _FENCE_OPEN.match(line)
        if opening is not None:
            fence = opening.group("fence")
            if fence[0] != "`" or "`" not in opening.group("info"):
                fence_character = fence[0]
                fence_length = len(fence)
            continue

        marker = line.rstrip(" \t")
        if marker == _TOC_START or marker == _TOC_END:
            markers.append((marker, start, end, newline))

    if not markers:
        return None
    if len(markers) != 2 or markers[0][0] != _TOC_START or markers[1][0] != _TOC_END:
        raise ValueError("原文中的 Doc Forge 目录标记不完整或顺序错误")
    return markers[0][1], markers[1][2], markers[1][3]


def _newline_style(markdown: str) -> str:
    for _, _, _, newline in _line_parts(markdown):
        if newline:
            return newline
    return "\n"


def _normalise_newlines(text: str, newline: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", newline)


def _toc_block(toc: str, newline: str) -> str:
    body = _normalise_newlines(toc.rstrip("\r\n"), newline)
    return newline.join((_TOC_START, "", body, "", _TOC_END))


def _without_managed_toc(markdown: str) -> str:
    span = _managed_marker_span(markdown)
    if span is None:
        return markdown
    start, end, _ = span
    return markdown[:start] + markdown[end:]


def _heading_text(children: Iterable[object]) -> str:
    parts: list[str] = []
    for child in children:
        if child.type in {"text", "code_inline", "image"}:
            parts.append(child.content)
        elif child.type in {"softbreak", "hardbreak"}:
            parts.append(" ")
        elif child.type == "html_inline":
            parts.append(re.sub(r"<[^>]*>", "", child.content))
    return " ".join("".join(parts).split())


def _slug(text: str) -> str:
    slug: list[str] = []
    pending_space = False
    for character in unescape(text).lower():
        if character.isspace():
            pending_space = bool(slug)
            continue
        category = unicodedata.category(character)
        if character == "-" or character.isalnum() or category.startswith("M"):
            if pending_space:
                slug.append("-")
            slug.append(character)
            pending_space = False
    return "".join(slug).strip("-")


def _unique_slug(base: str, used: set[str]) -> str:
    candidate = base
    suffix = 1
    while candidate in used:
        candidate = f"{base}-{suffix}"
        suffix += 1
    used.add(candidate)
    return candidate


def _escape_label(text: str) -> str:
    return text.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def render_toc(
    markdown: str,
    *,
    max_depth: int = 3,
    title: str = "目录",
    link_prefix: str = "",
) -> str:
    """Render a linked Markdown table of contents from heading tokens."""
    if not 1 <= max_depth <= 6:
        raise ValueError("目录层级必须在 1 到 6 之间")
    if not title.strip():
        raise ValueError("目录标题不能为空")

    tokens = _make_markdown().parse(_without_managed_toc(markdown))
    _set_heading_ids(tokens)
    headings: list[tuple[int, str, str]] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.type == "heading_open" and index + 1 < len(tokens):
            inline = tokens[index + 1]
            text = _inline_text(inline) if inline.type == "inline" else ""
            headings.append((int(token.tag[1]), text, token.meta["slug"]))
            index += 2
        else:
            index += 1

    visible = [heading for heading in headings if heading[0] <= max_depth]
    visible = [
        heading
        for heading in visible
        if any(character.isalnum() for character in heading[1])
    ]
    if not visible:
        raise ValueError(f"文档中没有可显示的 1 至 {max_depth} 级标题")

    base_level = min(level for level, _, _ in visible)
    lines = [f"## {_escape_label(title.strip())}", ""]
    for level, heading_text, slug in visible:
        indent = "  " * (level - base_level)
        lines.append(f"{indent}- [{_escape_label(heading_text)}]({link_prefix}#{slug})")
    return "\n".join(lines)


def insert_toc(markdown: str, toc: str) -> str:
    """Insert or replace the generated TOC block in a Markdown document."""
    span = _managed_marker_span(markdown)
    if span is None:
        raise ValueError(
            "原文中未找到成对的 Doc Forge 目录标记"
            "（<!-- doc-forge:toc:start --> 和 <!-- doc-forge:toc:end -->）；"
            "请先添加标记后再使用 --in-place"
        )
    start, end, end_newline = span
    block = _toc_block(toc, _newline_style(markdown))
    return markdown[:start] + block + end_newline + markdown[end:]
