"""Assemble ordered Markdown documents into one linked handbook."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
import os
from pathlib import Path
import tempfile
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from markdown_it import MarkdownIt
from markdown_it.common.utils import normalizeReference

from doc_forge.link_audit import (
    _closing_bracket,
    _html_inline_end,
    _is_escaped,
    _skip_code_span,
    parse_markdown_links,
)
from doc_forge.render import _inline_text, _make_markdown, _slug, _set_heading_ids

_TOC_PLACEHOLDER = "<!-- doc-forge:assemble-toc -->"
_URL_SAFE = "/@:+-._~"


@dataclass
class _Document:
    path: Path
    text: str
    title: str
    local_heading_ids: list[str]
    first_h1_index: int | None
    synthetic_heading: bool
    chapter_anchor: str = ""
    heading_map: dict[str, str] | None = None


def _line_starts(text: str) -> list[int]:
    starts = [0]
    starts.extend(index + 1 for index, character in enumerate(text) if character == "\n")
    if starts[-1] != len(text):
        starts.append(len(text))
    return starts


def _read_documents(source_paths: Sequence[Path], output_path: Path) -> list[_Document]:
    if not source_paths:
        raise ValueError("至少需要一个 Markdown 源文件。")

    output = output_path.resolve()
    documents: list[_Document] = []
    seen: set[Path] = set()
    parser = _make_markdown("zh")
    for source_path in source_paths:
        source = Path(source_path).resolve()
        if source in seen:
            raise ValueError(f"Markdown 源文件不能重复：{source}")
        seen.add(source)
        if source == output:
            raise ValueError("输出文件不能覆盖 Markdown 源文件。")
        if output_path.exists() and os.path.samefile(source, output_path):
            raise ValueError("输出文件不能覆盖 Markdown 源文件。")
        if not source.is_file():
            raise ValueError(f"Markdown 源文件不存在或不是普通文件：{source}")
        try:
            text = source.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            raise ValueError(f"Markdown 源文件不是有效的 UTF-8 文件：{source}") from error

        tokens = parser.parse(text)
        _set_heading_ids(tokens)
        heading_ids: list[str] = []
        title = ""
        first_h1_index: int | None = None
        heading_index = 0
        for index, token in enumerate(tokens):
            if token.type != "heading_open":
                continue
            heading_ids.append(str(token.meta["slug"]))
            inline = tokens[index + 1] if index + 1 < len(tokens) else None
            heading_text = _inline_text(inline).strip() if inline is not None else ""
            if token.tag == "h1" and title == "" and heading_text:
                title = heading_text
                first_h1_index = heading_index
            heading_index += 1

        if not title:
            title = source.stem or "未命名章节"
        documents.append(
            _Document(
                source,
                text,
                title,
                heading_ids,
                first_h1_index,
                first_h1_index is None,
            )
        )
    return documents


def _escape_inline_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def _escape_heading(value: str) -> str:
    escaped = _escape_inline_label(value)
    for character in "`*_{}()#+.!|>":
        escaped = escaped.replace(character, f"\\{character}")
    return escaped


def _chapter_fragment(document: _Document, text: str | None = None) -> str:
    content = document.text if text is None else text
    if document.synthetic_heading:
        return f"## {_escape_heading(document.title)}\n\n" + content
    return content


def _reference_definitions(text: str, environment: dict) -> list[tuple[str, int, int]]:
    starts = _line_starts(text)
    references = environment.get("references", {})
    definitions = [
        (key, *reference["map"])
        for key, reference in references.items()
        if isinstance(reference, dict) and "map" in reference
    ]
    definitions.extend(
        (reference["label"], *reference["map"])
        for reference in environment.get("duplicate_refs", [])
        if "label" in reference and "map" in reference
    )
    found: list[tuple[str, int, int]] = []
    for key, first_line, last_line in definitions:
        block_start = starts[first_line]
        block_end = starts[last_line] if last_line < len(starts) else len(text)
        opening = text.find("[", block_start, block_end)
        closing = _closing_bracket(text, opening, block_end) if opening >= 0 else None
        if closing is not None:
            found.append((normalizeReference(key), opening + 1, closing))
    return found


def _reference_use_edits(
    text: str,
    parser: MarkdownIt,
    environment: dict,
    suffixes: dict[str, str],
) -> list[tuple[int, int, str]]:
    starts = _line_starts(text)
    references = environment.get("references", {})
    if not isinstance(references, dict):
        return []

    edits: list[tuple[int, int, str]] = []
    for token in parser.parse(text, environment):
        if token.type != "inline" or not token.map:
            continue
        scan_start = starts[token.map[0]]
        scan_end = starts[token.map[1]] if token.map[1] < len(starts) else len(text)
        index = scan_start
        while index < scan_end:
            if text[index] == "`" and not _is_escaped(text, index):
                index = _skip_code_span(text, index, scan_end)
                continue
            if text[index] == "<" and not _is_escaped(text, index):
                html_end = _html_inline_end(text, index, scan_end)
                if html_end is not None:
                    index = html_end
                    continue

            image = text[index] == "!" and index + 1 < scan_end and text[index + 1] == "["
            opening = index + 1 if image else index
            image_label = opening == index and index > scan_start and text[index - 1] == "!"
            if text[opening] != "[" or image_label or _is_escaped(text, opening):
                index += 1
                continue

            closing = _closing_bracket(text, opening, scan_end)
            if closing is None:
                index += 1
                continue
            after_label = closing + 1
            if after_label < scan_end and text[after_label] == "(":
                index = closing + 1
                continue

            reference_open = after_label
            while reference_open < scan_end and text[reference_open] in " \t\r\n":
                reference_open += 1
            reference_close: int | None = None
            reference_label = text[opening + 1 : closing]
            if reference_open < scan_end and text[reference_open] == "[":
                reference_close = _closing_bracket(text, reference_open, scan_end)
                if reference_close is None:
                    index = closing + 1
                    continue
                reference_label = text[reference_open + 1 : reference_close] or reference_label
            key = normalizeReference(reference_label)
            suffix = suffixes.get(key)
            if not suffix:
                index = (reference_close + 1) if reference_close is not None else closing + 1
                continue

            if reference_close is not None:
                snippet = text[index : reference_close + 1]
                reference_insertion = reference_close
                addition = suffix if text[reference_open + 1 : reference_close] else (
                    text[opening + 1 : closing] + suffix
                )
                target_end = reference_close + 1
                edit = (reference_insertion, reference_insertion, addition)
            else:
                snippet = text[index : closing + 1]
                target_end = closing + 1
                edit = (target_end, target_end, f"[{text[opening + 1 : closing]}{suffix}]")

            parsed = parser.parseInline(snippet, {"references": references})[0]
            children = parsed.children or []
            target_attribute = "src" if children and children[0].type == "image" else "href"
            is_reference = bool(
                children
                and children[0].type in {"link_open", "image"}
                and children[0].attrGet(target_attribute) == references.get(key, {}).get("href")
            )
            if is_reference:
                edits.append(edit)
            index = max(target_end, closing + 1)
    return edits


def _rewrite_reference_collisions(text: str, suffixes: dict[str, str]) -> str:
    if not suffixes:
        return text
    parser = MarkdownIt()
    environment: dict = {}
    parser.parse(text, environment)
    edits = [
        (start, end, text[start:end] + suffix)
        for key, start, end in _reference_definitions(text, environment)
        if (suffix := suffixes.get(key))
    ]
    edits.extend(_reference_use_edits(text, parser, environment, suffixes))
    if not edits:
        return text
    pieces: list[str] = []
    cursor = 0
    for start, end, replacement in sorted(edits):
        if start < cursor:
            continue
        pieces.extend((text[cursor:start], replacement))
        cursor = end
    pieces.append(text[cursor:])
    return "".join(pieces)


def _reference_suffixes(documents: list[_Document]) -> list[dict[str, str]]:
    parser = MarkdownIt()
    document_keys: list[set[str]] = []
    all_keys: set[str] = set()
    for document in documents:
        environment: dict = {}
        parser.parse(document.text, environment)
        keys = {normalizeReference(key) for key in environment.get("references", {})}
        document_keys.append(keys)
        all_keys.update(keys)

    counts = Counter(key for keys in document_keys for key in keys)
    generated: set[str] = set()
    suffix_maps: list[dict[str, str]] = []
    for document_index, keys in enumerate(document_keys, start=1):
        suffixes: dict[str, str] = {}
        for key in keys:
            if counts[key] < 2:
                continue
            base = f"-docforge-{document_index}"
            suffix = base
            collision_index = 1
            candidate = normalizeReference(key + suffix)
            while candidate in all_keys or candidate in generated:
                suffix = f"{base}-{collision_index}"
                candidate = normalizeReference(key + suffix)
                collision_index += 1
            suffixes[key] = suffix
            generated.add(candidate)
        suffix_maps.append(suffixes)
    return suffix_maps


def _heading_ids(tokens: list, used: set[str]) -> list[str]:
    identifiers: list[str] = []
    for index, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        inline = tokens[index + 1] if index + 1 < len(tokens) else None
        heading = _inline_text(inline) if inline and inline.type == "inline" else ""
        base = _slug(heading)
        identifier = base
        suffix = 1
        while identifier in used:
            identifier = f"{base}-{suffix}"
            suffix += 1
        used.add(identifier)
        identifiers.append(identifier)
    return identifiers


def _assign_anchors(documents: list[_Document], texts: list[str]) -> None:
    used: set[str] = set()
    shell_tokens = _make_markdown("zh").parse("# 汇编手册\n\n## 目录\n")
    _heading_ids(shell_tokens, used)
    parser = _make_markdown("zh")
    for document, text in zip(documents, texts, strict=True):
        fragment = _chapter_fragment(document, text)
        identifiers = _heading_ids(parser.parse(fragment), used)
        heading_offset = 1 if document.synthetic_heading else 0
        source_ids = identifiers[heading_offset:]
        if len(source_ids) != len(document.local_heading_ids):
            raise ValueError(f"无法安全对应源文件中的标题锚点：{document.path}")
        document.heading_map = dict(zip(document.local_heading_ids, source_ids, strict=True))
        if document.synthetic_heading:
            if not identifiers:
                raise ValueError("无法为章节生成标题锚点。")
            document.chapter_anchor = identifiers[0]
        elif document.first_h1_index is not None:
            document.chapter_anchor = source_ids[document.first_h1_index]
        elif source_ids:
            document.chapter_anchor = source_ids[0]


def _rewrite_links(
    document: _Document,
    documents_by_path: dict[Path, _Document],
    output_path: Path,
    text: str | None = None,
) -> str:
    source_text = document.text if text is None else text
    replacements: list[tuple[int, int, str]] = []
    heading_map = document.heading_map or {}
    for link in parse_markdown_links(source_text):
        parsed = urlsplit(link.url)
        if parsed.scheme or parsed.netloc:
            continue

        decoded_path = unquote(parsed.path)
        if decoded_path:
            linked_path = Path(decoded_path)
            if not linked_path.is_absolute():
                linked_path = document.path.parent / linked_path
            target = linked_path.resolve()
        else:
            target = document.path

        if not link.is_image and target in documents_by_path:
            target_document = documents_by_path[target]
            fragment = unquote(parsed.fragment)
            if fragment:
                anchor = (target_document.heading_map or {}).get(fragment, fragment)
            else:
                anchor = target_document.chapter_anchor
            if anchor:
                replacement = f"#{quote(anchor, safe=_URL_SAFE)}"
                if replacement != source_text[link.start : link.end]:
                    replacements.append((link.start, link.end, replacement))
            continue

        if not decoded_path:
            if not link.is_image and parsed.fragment:
                fragment = unquote(parsed.fragment)
                anchor = heading_map.get(fragment)
                if anchor and anchor != fragment:
                    replacements.append(
                        (link.start, link.end, f"#{quote(anchor, safe=_URL_SAFE)}")
                    )
            continue

        if Path(decoded_path).is_absolute():
            continue
        relative_path = os.path.relpath(target, output_path.parent).replace(os.sep, "/")
        rewritten_path = quote(relative_path, safe=_URL_SAFE)
        replacement = urlunsplit(("", "", rewritten_path, parsed.query, parsed.fragment))
        if replacement != source_text[link.start : link.end]:
            replacements.append((link.start, link.end, replacement))

    if not replacements:
        return source_text
    chunks: list[str] = []
    cursor = 0
    for start, end, replacement in replacements:
        if start < cursor:
            continue
        chunks.extend((source_text[cursor:start], replacement))
        cursor = end
    chunks.append(source_text[cursor:])
    return "".join(chunks)


def _compose(documents: list[_Document], texts: list[str]) -> str:
    pieces = [f"# 汇编手册\n\n## 目录\n\n{_TOC_PLACEHOLDER}\n\n"]
    for document, text in zip(documents, texts, strict=True):
        fragment = _chapter_fragment(document, text)
        pieces.append(fragment)
        if fragment and not fragment.endswith("\n"):
            pieces.append("\n")
        pieces.append("\n")
    return "".join(pieces)


def build_handbook(source_paths: Sequence[Path], output_path: Path) -> Path:
    """Assemble Markdown files in order, write one handbook, and return its path."""
    output = Path(os.path.abspath(output_path))
    documents = _read_documents(source_paths, output)
    suffix_maps = _reference_suffixes(documents)
    source_texts = [
        _rewrite_reference_collisions(document.text, suffixes)
        for document, suffixes in zip(documents, suffix_maps, strict=True)
    ]
    _assign_anchors(documents, source_texts)

    documents_by_path = {document.path: document for document in documents}
    rewritten_texts = [
        _rewrite_links(document, documents_by_path, output.resolve(), text)
        for document, text in zip(documents, source_texts, strict=True)
    ]
    toc_lines = [
        f"- [{_escape_inline_label(document.title)}](#{quote(document.chapter_anchor, safe=_URL_SAFE)})"
        for document in documents
    ]
    final_markdown = _compose(documents, rewritten_texts).replace(
        _TOC_PLACEHOLDER, "\n".join(toc_lines), 1
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=output.parent,
            prefix=f".{output.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary.write(final_markdown)
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, output)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    return output


__all__ = ["build_handbook"]
