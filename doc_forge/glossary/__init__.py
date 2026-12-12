"""Scan Markdown documents for glossary terms and render reports."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

from markdown_it import MarkdownIt
from markdown_it.token import Token

_VISIBLE_INLINE_TYPES = {"text", "code_inline", "html_inline", "image"}
_DEFINITION_PLACEHOLDER = "待补充"
_MAX_EXCERPT_LENGTH = 180


@dataclass(frozen=True)
class GlossaryOccurrence:
    """A term occurrence with a relative source link and line excerpt."""

    path: str
    line: int
    excerpt: str
    source_link: str
    _source_path: Path | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class GlossaryEntry:
    """A discovered glossary term and all of its Markdown occurrences."""

    term: str
    occurrences: list[GlossaryOccurrence]
    count: int
    definition: str = _DEFINITION_PLACEHOLDER


def _inline_text(token: Token) -> str:
    if token.type not in _VISIBLE_INLINE_TYPES:
        return " " if token.type in {"softbreak", "hardbreak"} else ""
    return token.content


def _normalize_term(value: str) -> str:
    return " ".join(value.split()).strip()


def _terms_from_tokens(tokens: Sequence[Token]) -> list[str]:
    terms: list[str] = []
    strong_stack: list[list[str]] = []

    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            inline = next(
                (following for following in tokens[index + 1 :] if following.type == "inline"),
                None,
            )
            if inline is not None:
                heading = _normalize_term("".join(_inline_text(child) for child in inline.children or []))
                if heading:
                    terms.append(heading)

        if token.type != "inline":
            continue

        for child in token.children or []:
            if child.type == "strong_open":
                strong_stack.append([])
            elif child.type == "strong_close":
                if strong_stack:
                    bold_term = _normalize_term("".join(strong_stack.pop()))
                    if bold_term:
                        terms.append(bold_term)
            else:
                text = _inline_text(child)
                for fragments in strong_stack:
                    fragments.append(text)

    return terms


def _code_lines(tokens: Sequence[Token]) -> set[int]:
    excluded: set[int] = set()
    for token in tokens:
        if token.type in {"fence", "code_block"} and token.map:
            excluded.update(range(token.map[0], token.map[1]))
    return excluded


def _source_files(source: Path) -> tuple[Path, Path, list[Path]]:
    source = Path(source).resolve()
    if source.is_file():
        if source.suffix.lower() != ".md":
            raise ValueError(f"源文件不是 Markdown：{source}")
        return source.parent, source, [source]
    if not source.is_dir():
        raise ValueError(f"扫描路径不存在：{source}")

    files = sorted(
        (path for path in source.rglob("*") if path.is_file() and path.suffix.lower() == ".md"),
        key=lambda path: path.relative_to(source).as_posix().casefold(),
    )
    return source, source, files


def _term_pattern(term: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![A-Za-z0-9_]){re.escape(term)}(?![A-Za-z0-9_])", re.IGNORECASE)


def _excerpt(line: str) -> str:
    text = " ".join(line.split())
    if len(text) <= _MAX_EXCERPT_LENGTH:
        return text
    return f"{text[: _MAX_EXCERPT_LENGTH - 1].rstrip()}…"


def scan_glossary(source: Path, terms: Iterable[str] = ()) -> list[GlossaryEntry]:
    """Discover heading/bold/user terms and locate exact prose occurrences."""
    root, _, files = _source_files(Path(source))
    markdown = MarkdownIt()
    documents: list[tuple[Path, str, list[str], set[int]]] = []
    discovered: dict[str, str] = {}

    for path in files:
        text = path.read_text(encoding="utf-8")
        tokens = markdown.parse(text)
        for term in _terms_from_tokens(tokens):
            discovered.setdefault(term.casefold(), term)
        lines = text.splitlines()
        documents.append((path, path.relative_to(root).as_posix(), lines, _code_lines(tokens)))

    for term in terms:
        normalized = _normalize_term(str(term))
        if normalized:
            discovered.setdefault(normalized.casefold(), normalized)

    entries: list[GlossaryEntry] = []
    for term in sorted(discovered.values(), key=lambda value: (value.casefold(), value)):
        pattern = _term_pattern(term)
        occurrences: list[GlossaryOccurrence] = []
        for path, relative_path, lines, excluded_lines in documents:
            encoded_path = quote(relative_path, safe="/@:+-._~")
            for line_index, line_text in enumerate(lines):
                if line_index in excluded_lines:
                    continue
                if not pattern.search(line_text):
                    continue
                occurrence_line = line_index + 1
                occurrence = GlossaryOccurrence(
                    path=relative_path,
                    line=occurrence_line,
                    excerpt=_excerpt(line_text),
                    source_link=f"{encoded_path}#L{occurrence_line}",
                    _source_path=path,
                )
                occurrences.extend(occurrence for _ in pattern.finditer(line_text))
        entries.append(
            GlossaryEntry(
                term=term,
                occurrences=occurrences,
                count=len(occurrences),
            )
        )

    return entries


def render_terminal(entries: Sequence[GlossaryEntry]) -> str:
    """Render a compact terminal glossary report."""
    if not entries:
        return "Markdown 词汇表为空。"

    lines = [f"Markdown 词汇表：{len(entries)} 个词条"]
    for entry in entries:
        lines.append(f"{entry.term}（{entry.count} 次）— {entry.definition}")
        for occurrence in entry.occurrences:
            lines.append(
                f"  {occurrence.path}:{occurrence.line}  {occurrence.excerpt}"
            )
    return "\n".join(lines)


def _markdown_text(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("`", "\\`")
        .replace("*", "\\*")
        .replace("_", "\\_")
        .replace("[", "\\[")
        .replace("]", "\\]")
        .replace("\n", " ")
    )


def _markdown_link(occurrence: GlossaryOccurrence, relative_to: Path | None) -> str:
    if relative_to is None or occurrence._source_path is None:
        return occurrence.source_link
    relative_path = Path(
        os.path.relpath(occurrence._source_path, Path(relative_to).resolve())
    ).as_posix()
    encoded_path = quote(relative_path, safe="/@:+-._~")
    return f"{encoded_path}#L{occurrence.line}"


def render_markdown(
    entries: Sequence[GlossaryEntry], relative_to: Path | None = None
) -> str:
    """Render Markdown; optionally rebase source links from the report directory."""
    lines = ["# Markdown 词汇表", ""]
    if not entries:
        lines.extend(["未发现词条。", ""])
        return "\n".join(lines)

    lines.extend([f"词条数：{len(entries)}", ""])
    for entry in entries:
        lines.extend(
            [
                f"## {_markdown_text(entry.term)}",
                "",
                f"定义：{_markdown_text(entry.definition)}",
                "",
                f"出现次数：{entry.count}",
                "",
            ]
        )
        for occurrence in entry.occurrences:
            location = f"{occurrence.path}:{occurrence.line}"
            source_link = _markdown_link(occurrence, relative_to)
            lines.append(
                f"- [{_markdown_text(location)}]({source_link})：{_markdown_text(occurrence.excerpt)}"
            )
        lines.append("")
    return "\n".join(lines)


__all__ = [
    "GlossaryEntry",
    "GlossaryOccurrence",
    "render_markdown",
    "render_terminal",
    "scan_glossary",
]
