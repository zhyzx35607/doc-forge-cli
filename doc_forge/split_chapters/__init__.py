"""Preview and apply a safe split of a Markdown document into chapters."""

from __future__ import annotations

from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from doc_forge.link_audit import parse_markdown_links
from doc_forge.render import _inline_text, _make_markdown, _set_heading_ids, _slug


@dataclass(frozen=True)
class SplitChapter:
    """One generated chapter and the heading anchor used by its TOC entry."""

    title: str
    path: Path
    anchor: str


@dataclass(frozen=True)
class _PlannedFile:
    path: Path
    content: bytes


@dataclass(frozen=True)
class SplitPlan:
    """A preview-only snapshot of all files a chapter split will create."""

    source: Path
    output: Path
    level: int
    chapters: tuple[SplitChapter, ...]
    files: tuple[_PlannedFile, ...] = field(repr=False)
    source_content: bytes = field(repr=False)
    image_sources: tuple[tuple[Path, bytes], ...] = field(default=(), repr=False)


@dataclass(frozen=True)
class _Heading:
    line: int
    title: str
    anchor: str


_CONFLICT = "输出目标已存在，请更换输出目录或清除冲突文件。"


def _read_source(source: Path) -> bytes:
    if not source.is_file():
        raise ValueError(f"Markdown 源文件不存在或不是普通文件：{source}")
    try:
        source.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"Markdown 源文件不是有效的 UTF-8 文件：{source}") from error
    return source.read_bytes()


def _line_starts(text: str) -> list[int]:
    starts = [0]
    starts.extend(index + 1 for index, character in enumerate(text) if character == "\n")
    return starts


def _image_source(source: Path, url: str) -> Path | None:
    parsed = urlsplit(url)
    if parsed.scheme or parsed.netloc or not parsed.path:
        return None
    decoded = unquote(parsed.path)
    candidate = Path(decoded) if decoded.startswith("/") else source.parent / decoded
    candidate = candidate.resolve()
    if not candidate.is_file():
        raise ValueError(f"本地图片文件不存在：{candidate}")
    return candidate


def _unique_path(base: str, suffix: str, used: set[str]) -> str:
    candidate = base
    count = 1
    while f"{candidate}{suffix}".casefold() in used:
        candidate = f"{base}-{count}"
        count += 1
    used.add(f"{candidate}{suffix}".casefold())
    return candidate


def _markdown_label(text: str) -> str:
    return re.sub(r"([\\\[\]])", r"\\\1", text)


def _carry_forward_references(
    parser,
    source_text: str,
    chapter_text: str,
    chapter_start: int,
    chapter_end: int,
    references: dict,
) -> str:
    if not references:
        return chapter_text

    environment = {"references": {key: dict(value) for key, value in references.items()}}
    tokens = parser.parse(chapter_text, environment)
    used_targets = {
        target
        for token in tokens
        if token.type == "inline"
        for child in token.children or ()
        if child.type in {"link_open", "image"}
        if (target := child.attrGet("href") if child.type == "link_open" else child.attrGet("src"))
    }
    if not used_targets:
        return chapter_text

    source_lines = source_text.splitlines(keepends=True)
    source_starts = _line_starts(source_text)
    definitions: list[str] = []
    for reference in references.values():
        target = reference.get("href")
        line_map = reference.get("map")
        if not isinstance(target, str) or target not in used_targets or not line_map:
            continue
        first, last = line_map
        definition_start = source_starts[first]
        if chapter_start <= definition_start < chapter_end:
            continue
        definition = "".join(source_lines[first:last]).rstrip("\r\n")
        if definition:
            definitions.append(definition)

    if not definitions:
        return chapter_text

    separator = "" if not chapter_text else (
        "\n\n" if not chapter_text.endswith("\n\n") else ""
    )
    return chapter_text + separator + "\n".join(definitions) + "\n"


def _validate_destinations(output: Path, relative_paths: tuple[Path, ...]) -> None:
    if os.path.lexists(output) and (output.is_symlink() or not output.is_dir()):
        raise ValueError(f"输出路径不是普通目录：{output}")
    for relative in relative_paths:
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("生成文件路径超出输出目录。")
        target = output / relative
        if os.path.lexists(target):
            raise ValueError(_CONFLICT)
        parent = target.parent
        while parent != output and parent.is_relative_to(output):
            if os.path.lexists(parent) and (parent.is_symlink() or not parent.is_dir()):
                raise ValueError(f"输出路径包含非目录或符号链接：{parent}")
            parent = parent.parent
        if os.path.lexists(output) and output.is_symlink():
            raise ValueError(f"输出路径包含符号链接：{output}")


def plan_split_chapters(source: Path, output: Path, level: int = 2) -> SplitPlan:
    """Analyze a Markdown split without creating or changing any files."""
    source = Path(os.path.abspath(source))
    output = Path(os.path.abspath(output))
    if not 1 <= level <= 6:
        raise ValueError("标题层级必须在 1 到 6 之间。")
    if source == output or source in output.parents:
        raise ValueError("输出目录不能是源文件或位于源文件内部。")

    source_content = _read_source(source)
    text = source_content.decode("utf-8")
    starts = _line_starts(text)
    markdown = _make_markdown("zh")
    source_environment: dict[str, object] = {}
    tokens = markdown.parse(text, source_environment)
    references = source_environment.get("references", {})
    if not isinstance(references, dict):
        references = {}
    _set_heading_ids(tokens)
    headings: list[_Heading] = []
    selected: list[tuple[int, str, str]] = []
    for index, token in enumerate(tokens):
        if token.type != "heading_open" or not token.map:
            continue
        inline = tokens[index + 1] if index + 1 < len(tokens) else None
        title = _inline_text(inline).strip() if inline is not None else ""
        heading = _Heading(int(token.map[0]), title, str(token.meta["slug"]))
        headings.append(heading)
        if int(token.tag[1]) == level:
            selected.append((heading.line, heading.title, heading.anchor))

    if not selected:
        raise ValueError(f"没有找到 {level} 级标题，无法拆分章节。")

    boundary_offsets = [starts[line] for line, _, _ in selected]
    chapter_ranges = [(0, boundary_offsets[1] if len(boundary_offsets) > 1 else len(text))]
    chapter_ranges.extend(
        (boundary_offsets[index], boundary_offsets[index + 1] if index + 1 < len(boundary_offsets) else len(text))
        for index in range(1, len(boundary_offsets))
    )

    chapter_names: set[str] = set()
    chapters: list[SplitChapter] = []
    for index, (_, title, anchor) in enumerate(selected, start=1):
        name = _unique_path(_slug(title) if title else f"chapter-{index}", ".md", chapter_names)
        chapters.append(SplitChapter(title or f"章节 {index}", Path("chapters") / f"{name}.md", anchor))

    chapter_heading_targets: dict[str, tuple[Path, str]] = {}
    chapter_anchors: list[str | None] = [None] * len(chapters)
    chapter_texts: list[str] = []
    for chapter_index, (start, end) in enumerate(chapter_ranges):
        chapter_text = _carry_forward_references(
            markdown, text, text[start:end], start, end, references
        )
        chapter_texts.append(chapter_text)
        local_tokens = _make_markdown("zh").parse(chapter_text)
        _set_heading_ids(local_tokens)
        local_headings = [token for token in local_tokens if token.type == "heading_open"]
        source_headings = [
            heading
            for heading in headings
            if starts[heading.line] >= start and starts[heading.line] < end
        ]
        if len(local_headings) != len(source_headings):
            raise ValueError("拆分后无法安全对应标题锚点，请检查 Markdown 结构。")
        for source_heading, local_heading in zip(source_headings, local_headings):
            local_anchor = str(local_heading.meta["slug"])
            chapter_heading_targets[source_heading.anchor] = (chapters[chapter_index].path, local_anchor)
            if source_heading.anchor == selected[chapter_index][2]:
                chapter_anchors[chapter_index] = local_anchor

    chapters = [
        SplitChapter(chapter.title, chapter.path, chapter_anchors[index] or chapter.anchor)
        for index, chapter in enumerate(chapters)
    ]

    source_images: dict[Path, bytes] = {}
    image_paths: dict[Path, Path] = {}
    used_asset_names: set[str] = set()
    for chapter_text in chapter_texts:
        links = parse_markdown_links(chapter_text)
        for link in links:
            if not link.is_image:
                continue
            source_image = _image_source(source, link.url)
            if source_image is None or source_image in image_paths:
                continue
            image_bytes = source_image.read_bytes()
            source_images[source_image] = image_bytes
            original_name = source_image.name or "image"
            stem = Path(original_name).stem or "image"
            suffix = Path(original_name).suffix
            name = _unique_path(stem, suffix, used_asset_names)
            image_paths[source_image] = Path("assets") / f"{name}{suffix}"

    planned_files: list[_PlannedFile] = []
    for chapter_index, (chapter, chapter_text) in enumerate(zip(chapters, chapter_texts)):
        links = parse_markdown_links(chapter_text)
        replacements: dict[tuple[int, int], str] = {}
        for link in links:
            parsed = urlsplit(link.url)
            if link.is_image:
                source_image = _image_source(source, link.url)
                if source_image is not None:
                    asset_path = image_paths[source_image]
                    relative_path = Path(os.path.relpath(asset_path, chapter.path.parent)).as_posix()
                    new_path = quote(relative_path, safe="/@:+-._~")
                    replacement = urlunsplit(("", "", new_path, parsed.query, parsed.fragment))
                    replacements[(link.start, link.end)] = replacement
                continue

            fragment = unquote(parsed.fragment)
            if not fragment or parsed.scheme or parsed.netloc:
                continue
            link_path = unquote(parsed.path)
            same_source = not link_path
            if link_path:
                if link_path.startswith("/"):
                    linked_path = Path(link_path).resolve()
                else:
                    linked_path = (source.parent / link_path).resolve()
                same_source = linked_path == source.resolve()
            target = chapter_heading_targets.get(fragment) if same_source else None
            if target is None:
                continue
            target_path, target_anchor = target
            relative_path = Path(os.path.relpath(target_path, chapter.path.parent)).as_posix()
            new_path = quote(relative_path, safe="/@:+-._~")
            new_fragment = quote(target_anchor, safe="-._~")
            replacements[(link.start, link.end)] = urlunsplit(
                ("", "", new_path, parsed.query, new_fragment)
            )

        output_parts: list[str] = []
        cursor = 0
        for (start, end), replacement in sorted(replacements.items()):
            if start < cursor:
                continue
            output_parts.extend((chapter_text[cursor:start], replacement))
            cursor = end
        output_parts.append(chapter_text[cursor:])
        planned_files.append(_PlannedFile(chapter.path, "".join(output_parts).encode("utf-8")))

    toc_lines = ["# 章节目录", ""]
    for chapter in chapters:
        path = quote(chapter.path.as_posix(), safe="/@:+-._~")
        anchor = quote(chapter.anchor, safe="-._~")
        toc_lines.append(f"- [{_markdown_label(chapter.title)}]({path}#{anchor})")
    planned_files.append(_PlannedFile(Path("index.md"), ("\n".join(toc_lines) + "\n").encode("utf-8")))
    planned_files.extend(
        _PlannedFile(path, source_images[source_image])
        for source_image, path in image_paths.items()
    )

    relative_paths = tuple(file.path for file in planned_files)
    _validate_destinations(output, relative_paths)
    return SplitPlan(
        source=source,
        output=output,
        level=level,
        chapters=tuple(chapters),
        files=tuple(planned_files),
        source_content=source_content,
        image_sources=tuple(source_images.items()),
    )


def render_split_preview(plan: SplitPlan) -> str:
    """Render the ordered chapter destinations without writing any files."""
    lines = [f"将生成 {len(plan.chapters)} 个章节文件和 index.md 目录页。"]
    for index, chapter in enumerate(plan.chapters, start=1):
        lines.append(f"第 {index} 章：{chapter.title} → {chapter.path.as_posix()}")
    image_count = sum(file.path.parts[0] == "assets" for file in plan.files)
    if image_count:
        lines.append(f"将复制 {image_count} 个本地图片资源。")
    return "\n".join(lines)


def _check_plan(plan: SplitPlan) -> None:
    if plan.source.read_bytes() != plan.source_content:
        raise ValueError(f"预览后源文件已变化，请重新预览：{plan.source}")
    for image_source, expected in plan.image_sources:
        try:
            current = image_source.read_bytes()
        except OSError as error:
            raise ValueError(f"预览后图片文件已变化，请重新预览：{image_source}") from error
        if current != expected:
            raise ValueError(f"预览后图片文件已变化，请重新预览：{image_source}")
    _validate_destinations(plan.output, tuple(file.path for file in plan.files))


def apply_split_chapters(plan: SplitPlan) -> None:
    """Create all planned files exclusively; existing targets are never replaced."""
    _check_plan(plan)
    created: list[Path] = []
    try:
        for file in plan.files:
            target = plan.output / file.path
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.parent.is_symlink():
                raise ValueError(f"输出路径包含符号链接：{target.parent}")
            with target.open("xb") as stream:
                created.append(target)
                stream.write(file.content)
    except BaseException as error:
        for target in reversed(created):
            target.unlink(missing_ok=True)
        if isinstance(error, FileExistsError):
            raise ValueError(_CONFLICT) from error
        raise


__all__ = [
    "SplitChapter",
    "SplitPlan",
    "apply_split_chapters",
    "plan_split_chapters",
    "render_split_preview",
]
