"""Generate Markdown tables of contents from document headings."""

from __future__ import annotations

from collections.abc import Iterable
from html import unescape
import os
import re
import unicodedata
from urllib.parse import quote

from markdown_it import MarkdownIt

_TOC_START = "<!-- doc-forge:toc:start -->"
_TOC_END = "<!-- doc-forge:toc:end -->"
_TOC_BLOCK = re.compile(
    rf"(?m)^{re.escape(_TOC_START)}[ \t]*\r?\n.*?^{re.escape(_TOC_END)}[ \t]*(?:\r?\n|$)",
    re.DOTALL,
)


def _without_managed_toc(markdown: str) -> str:
    start = markdown.find(_TOC_START)
    end = markdown.find(_TOC_END)
    if start == -1 and end == -1:
        return markdown
    if start == -1 or end == -1 or end < start:
        raise ValueError("原文中的 Doc Forge 目录标记不完整或顺序错误")
    return _TOC_BLOCK.sub("", markdown, count=1)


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

    tokens = MarkdownIt("commonmark").parse(_without_managed_toc(markdown))
    headings: list[tuple[int, str, str]] = []
    used_slugs: set[str] = set()
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.type == "heading_open" and index + 1 < len(tokens):
            inline = tokens[index + 1]
            text = _heading_text(inline.children or [])
            if text:
                base_slug = _slug(text)
                if base_slug:
                    slug = _unique_slug(base_slug, used_slugs)
                    headings.append((int(token.tag[1]), text, slug))
            index += 2
        else:
            index += 1

    visible = [heading for heading in headings if heading[0] <= max_depth]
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
    start = markdown.find(_TOC_START)
    end = markdown.find(_TOC_END)
    block = f"{_TOC_START}\n\n{toc.rstrip()}\n\n{_TOC_END}"

    if start != -1 or end != -1:
        if start == -1 or end == -1 or end < start:
            raise ValueError("原文中的 Doc Forge 目录标记不完整或顺序错误")
        match = _TOC_BLOCK.search(markdown)
        if match is None:
            raise ValueError("原文中的 Doc Forge 目录标记格式无效")
        return markdown[:match.start()] + block + markdown[match.end():]

    lines = markdown.splitlines(keepends=True)
    frontmatter_end = 0
    if lines and lines[0].strip() == "---":
        for line_number in range(1, len(lines)):
            if lines[line_number].strip() in {"---", "..."}:
                frontmatter_end = line_number + 1
                break
        else:
            raise ValueError("Markdown Front Matter 缺少结束标记")

    heading_line = frontmatter_end
    while heading_line < len(lines) and not lines[heading_line].strip():
        heading_line += 1
    if heading_line < len(lines) and re.match(r"^ {0,3}#(?!#)(?:\s|$)", lines[heading_line]):
        insertion_line = heading_line + 1
    else:
        insertion_line = frontmatter_end
    while insertion_line < len(lines) and not lines[insertion_line].strip():
        insertion_line += 1

    offset = sum(len(line) for line in lines[:insertion_line])
    before = markdown[:offset]
    after = markdown[offset:]
    if before and not before.endswith("\n\n"):
        before = before.rstrip("\r\n") + "\n\n"
    separator = "\n\n" if after else "\n"
    return before + block + separator + after
