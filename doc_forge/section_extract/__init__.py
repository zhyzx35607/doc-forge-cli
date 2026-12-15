"""List Markdown sections and safely extract selected sections with resources."""

from __future__ import annotations

import itertools
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from markdown_it.token import Token

from doc_forge.link_audit import _line_starts, parse_markdown_links
from doc_forge.render import _inline_text, _make_markdown, _set_heading_ids
from doc_forge.split_chapters import _image_source, _unique_path


@dataclass(frozen=True)
class Section:
    """A source heading and its inclusive, one-based section line range."""

    id: str
    title: str
    level: int
    line: int
    end_line: int


@dataclass(frozen=True)
class _PlannedFile:
    path: Path
    content: bytes


@dataclass(frozen=True)
class ExtractPlan:
    """An immutable, write-free preview of a section extraction."""

    source: Path
    output: Path
    markdown: str
    warnings: tuple[str, ...]
    source_content: bytes = field(repr=False)
    files: tuple[_PlannedFile, ...] = field(default=(), repr=False)
    image_sources: tuple[tuple[Path, bytes], ...] = field(default=(), repr=False)


_CONFLICT = "输出目标已存在，请更换输出文件或清除冲突文件。"
_URL_SAFE = "/@+-._~"


def _read_source(source: Path) -> tuple[bytes, str]:
    if not source.is_file():
        raise ValueError(f"Markdown 源文件不存在或不是普通文件：{source}")
    content = source.read_bytes()
    try:
        return content, content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(f"Markdown 源文件不是有效的 UTF-8 文件：{source}") from error


def _mask_frontmatter(text: str) -> str:
    starts = _line_starts(text)
    first = text[: starts[1]].rstrip("\r\n").lstrip("\ufeff")
    if first.strip(" \t") != "---":
        return text
    for first_offset, last_offset in itertools.pairwise(starts[1:]):
        if text[first_offset:last_offset].strip(" \t\r\n") in {"---", "..."}:
            return re.sub(r"[^\r\n]", " ", text[:last_offset]) + text[last_offset:]
    return text


def _parser():
    parser = _make_markdown("zh")
    parser.options["store_labels"] = True
    parser.options["inline_definitions"] = True
    return parser


def _sections(text: str, tokens: list[Token]) -> list[Section]:
    _set_heading_ids(tokens)
    headings: list[tuple[str, str, int, int]] = []
    for index, token in enumerate(tokens):
        if token.type != "heading_open" or not token.map:
            continue
        inline = tokens[index + 1] if index + 1 < len(tokens) else None
        title = _inline_text(inline).strip() if inline is not None else ""
        headings.append((str(token.meta["slug"]), title, int(token.tag[1:]), token.map[0] + 1))
    starts = _line_starts(text)
    line_count = 0 if not text else len(starts) - 1 - int(starts[-1] == starts[-2])
    sections: list[Section] = []
    for index, (section_id, title, level, line) in enumerate(headings):
        end_line = next(
            (later_line - 1 for _, _, later_level, later_line in headings[index + 1 :] if later_level <= level),
            line_count,
        )
        sections.append(Section(section_id, title, level, line, end_line))
    return sections


def list_sections(source: Path) -> list[Section]:
    """List real ATX and Setext headings using whole-document unique IDs."""
    _, text = _read_source(Path(source))
    return _sections(text, _parser().parse(_mask_frontmatter(text)))


def render_section_list(sections: Sequence[Section]) -> str:
    """Render selectable section IDs, heading levels and source line ranges."""
    if not sections:
        return "没有找到可提取的章节标题。"
    return "\n".join(
        f"{section.id}\t{'#' * section.level} {section.title}\t（第 {section.line}–{section.end_line} 行）"
        for section in sections
    )


def _selected_ranges(sections: list[Section], section_ids: Sequence[str]) -> list[tuple[int, int]]:
    if isinstance(section_ids, (str, bytes)) or not isinstance(section_ids, Sequence):
        raise TypeError("章节 ID 必须是字符串序列。")
    if not section_ids:
        raise ValueError("至少选择一个章节 ID。")
    if any(not isinstance(section_id, str) for section_id in section_ids):
        raise TypeError("章节 ID 必须是字符串。")
    requested = set(section_ids)
    unknown = requested.difference(section.id for section in sections)
    if unknown:
        raise ValueError(f"未知章节 ID：{'、'.join(sorted(unknown))}")
    merged: list[tuple[int, int]] = []
    for section in sections:
        if section.id not in requested:
            continue
        start, end = section.line - 1, section.end_line
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _reference_labels(tokens: Sequence[Token]) -> set[str]:
    labels: set[str] = set()
    for token in tokens:
        if token.type in {"link_open", "image"} and isinstance(token.meta.get("label"), str):
            labels.add(token.meta["label"])
        if token.children:
            labels.update(_reference_labels(token.children))
    return labels


def _definition_text(text: str, starts: list[int], token: Token, reference: dict) -> str:
    first, last = token.map or (0, 0)
    original = text[starts[first] : starts[last]].rstrip("\r\n")
    if re.match(r"^[ \t]{0,3}\[", original):
        return original
    label = re.sub(r"[\r\n]+", " ", str(token.meta["label"]))
    destination = "<" + quote(str(reference["href"]), safe="/:@?&=+#%-._~!$'()*,;") + ">"
    definition = f"[{label}]: {destination}"
    title = reference.get("title")
    if title:
        escaped = str(title).replace("\\", "\\\\").replace('"', '\\"')
        definition += f' "{escaped}"'
    return definition


def _extract_markdown(
    text: str,
    tokens: list[Token],
    references: dict,
    ranges: list[tuple[int, int]],
) -> str:
    starts = _line_starts(text)
    definitions = [token for token in tokens if token.type == "definition" and token.map]
    markdown = "\n\n".join(text[starts[first] : starts[last]] for first, last in ranges)
    environment = {"references": {key: dict(value) for key, value in references.items()}}
    needed = _reference_labels(_parser().parse(markdown, environment))
    carried: list[str] = []
    for token in definitions:
        key = token.meta.get("id")
        reference = references.get(key)
        if (
            key in needed
            and isinstance(reference, dict)
            and reference.get("map") == token.map
            and not any(first <= token.map[0] < last for first, last in ranges)
        ):
            carried.append(_definition_text(text, starts, token, reference))
            needed.remove(key)
    if carried:
        markdown = "\n".join(carried) + "\n\n" + markdown
    return markdown


def _relative_url(target: Path, output: Path) -> str:
    return quote(Path(os.path.relpath(target, output.parent)).as_posix(), safe=_URL_SAFE)


def _validate_parents(target: Path) -> None:
    for parent in target.parents:
        if os.path.lexists(parent) and (parent.is_symlink() or not parent.is_dir()):
            raise ValueError(f"输出路径包含非目录或符号链接：{parent}")


def _validate_destinations(source: Path, output: Path, files: Sequence[_PlannedFile]) -> None:
    if output.resolve() == source.resolve():
        raise ValueError("输出文件不能覆盖 Markdown 源文件。")
    for target in (output, *(file.path for file in files)):
        if os.path.lexists(target):
            raise ValueError(_CONFLICT)
        _validate_parents(target)


def plan_extract_sections(source: Path, output: Path, section_ids: Sequence[str]) -> ExtractPlan:
    """Preview selected sections and resource copies without writing anything."""
    source = Path(os.path.abspath(source))
    output = Path(os.path.abspath(output))
    _validate_destinations(source, output, ())
    source_content, text = _read_source(source)
    environment: dict = {}
    tokens = _parser().parse(_mask_frontmatter(text), environment)
    sections = _sections(text, tokens)
    ranges = _selected_ranges(sections, section_ids)
    references = environment.get("references", {})
    markdown = _extract_markdown(text, tokens, references, ranges)
    retained = [section for section in sections if any(first <= section.line - 1 < last for first, last in ranges)]
    local_tokens = _parser().parse(markdown)
    _set_heading_ids(local_tokens)
    local_ids = [str(token.meta["slug"]) for token in local_tokens if token.type == "heading_open"]
    if len(local_ids) != len(retained):
        raise ValueError("所选章节包含无法独立保留的 Markdown 标题结构。")
    heading_ids = dict(zip((section.id for section in retained), local_ids))
    source_ids = {section.id for section in sections}
    asset_directory = output.parent / f"{output.stem}_assets"
    image_paths: dict[Path, Path] = {}
    image_sources: dict[Path, bytes] = {}
    used_names: set[str] = set()
    replacements: dict[tuple[int, int], str] = {}
    warnings: list[str] = []
    warned: set[str] = set()
    links = parse_markdown_links(markdown)
    image_spans = {(link.start, link.end) for link in links if link.is_image}
    for link in links:
        span = (link.start, link.end)
        if span in replacements:
            continue
        parsed = urlsplit(link.url)
        if parsed.scheme or parsed.netloc:
            continue
        if span in image_spans:
            image = _image_source(source, link.url)
            if image is not None:
                if image not in image_paths:
                    name = _unique_path(image.stem or "image", image.suffix, used_names)
                    image_paths[image] = asset_directory / f"{name}{image.suffix}"
                    image_sources[image] = image.read_bytes()
                replacements[span] = urlunsplit(
                    ("", "", _relative_url(image_paths[image], output), parsed.query, parsed.fragment)
                )
            continue
        decoded_path = unquote(parsed.path)
        target = source if not decoded_path else (
            Path(decoded_path) if decoded_path.startswith("/") else source.parent / decoded_path
        )
        same_source = target.resolve() == source.resolve()
        fragment = unquote(parsed.fragment)
        if same_source and fragment:
            if fragment in heading_ids:
                replacements[span] = urlunsplit(("", "", "", parsed.query, quote(heading_ids[fragment], safe="-._~")))
            else:
                replacements[span] = urlunsplit(("", "", _relative_url(source, output), parsed.query, parsed.fragment))
                if fragment not in warned:
                    reason = "未选中的标题链接已保留指向源文件" if fragment in source_ids else "源文件中未找到标题链接，已保留指向源文件"
                    warnings.append(f"{reason}：#{fragment}")
                    warned.add(fragment)
        elif decoded_path and not decoded_path.startswith("/"):
            replacements[span] = urlunsplit(("", "", _relative_url(target.resolve(), output), parsed.query, parsed.fragment))
        elif not decoded_path and parsed.query:
            replacements[span] = urlunsplit(("", "", _relative_url(source, output), parsed.query, parsed.fragment))
    for (first, last), replacement in sorted(replacements.items(), reverse=True):
        markdown = markdown[:first] + replacement + markdown[last:]
    files = tuple(_PlannedFile(target, image_sources[image]) for image, target in image_paths.items())
    _validate_destinations(source, output, files)
    return ExtractPlan(source, output, markdown, tuple(warnings), source_content, files, tuple(image_sources.items()))


def _check_plan(plan: ExtractPlan) -> None:
    for source, expected, description in (
        (plan.source, plan.source_content, "源文件"),
        *((image, content, "图片文件") for image, content in plan.image_sources),
    ):
        try:
            current = source.read_bytes()
        except OSError as error:
            raise ValueError(f"预览后{description}已变化，请重新预览：{source}") from error
        if current != expected:
            raise ValueError(f"预览后{description}已变化，请重新预览：{source}")
    _validate_destinations(plan.source, plan.output, plan.files)


def _make_parents(target: Path, created: list[Path]) -> None:
    missing: list[Path] = []
    parent = target.parent
    while not os.path.lexists(parent):
        missing.append(parent)
        parent = parent.parent
    _validate_parents(target)
    for directory in reversed(missing):
        try:
            directory.mkdir()
        except FileExistsError:
            if directory.is_symlink() or not directory.is_dir():
                raise ValueError(f"输出路径包含非目录或符号链接：{directory}")
        else:
            created.append(directory)


def apply_extract_sections(plan: ExtractPlan) -> None:
    """Exclusively create planned files, rolling back newly created paths on failure."""
    if not isinstance(plan, ExtractPlan):
        raise TypeError("请提供 plan_extract_sections 生成的提取计划。")
    _check_plan(plan)
    created_files: list[Path] = []
    created_directories: list[Path] = []
    files = (*plan.files, _PlannedFile(plan.output, plan.markdown.encode("utf-8")))
    try:
        for file in files:
            _make_parents(file.path, created_directories)
            _validate_parents(file.path)
            with file.path.open("xb") as stream:
                created_files.append(file.path)
                stream.write(file.content)
    except BaseException as error:
        for target in reversed(created_files):
            target.unlink(missing_ok=True)
        for directory in reversed(created_directories):
            try:
                directory.rmdir()
            except OSError:
                pass
        if isinstance(error, FileExistsError):
            raise ValueError(_CONFLICT) from error
        raise


__all__ = [
    "ExtractPlan",
    "Section",
    "apply_extract_sections",
    "list_sections",
    "plan_extract_sections",
    "render_section_list",
]
