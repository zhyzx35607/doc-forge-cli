"""Export a Markdown handbook or document directly as an EPUB 3 file."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

from doc_forge.publish import publish
from doc_forge.render import MARKDOWN_SUFFIXES

_HTML_RESOURCE = re.compile(r'''\b(?:src|href)\s*=\s*(["'])(.*?)\1''', re.IGNORECASE)


def _file_title(source: Path) -> str:
    tokens = MarkdownIt("default").parse(source.read_text(encoding="utf-8"))
    for index, token in enumerate(tokens):
        if token.type != "heading_open" or token.tag != "h1":
            continue
        inline = tokens[index + 1]
        title = "".join(
            child.content
            for child in inline.children or []
            if child.type in {"text", "code_inline", "html_inline"}
        ).strip()
        if title:
            return title
    return source.stem.replace("-", " ").replace("_", " ").strip().title() or "文档"


def _local_resources(
    sources: Sequence[Path],
) -> tuple[Path, list[tuple[Path, Path]]]:
    """Return linked local files, preserving paths from their shared root."""
    markdown = MarkdownIt("default", {"html": True})
    references: list[tuple[Path, str]] = []
    for source in sources:
        tokens = markdown.parse(source.read_text(encoding="utf-8"))
        pending = list(tokens)
        while pending:
            token = pending.pop()
            if token.children:
                pending.extend(token.children)
            if token.type == "image":
                value = token.attrGet("src")
                if value:
                    references.append((source, value))
            elif token.type == "link_open":
                value = token.attrGet("href")
                if value:
                    references.append((source, value))
            elif token.type in {"html_inline", "html_block"}:
                references.extend(
                    (source, match.group(2))
                    for match in _HTML_RESOURCE.finditer(token.content)
                )

    configured_roots = [
        next(
            (parent for parent in source.parents if (parent / "doc-forge.toml").is_file()),
            None,
        )
        for source in sources
    ]
    root = (
        configured_roots[0]
        if configured_roots[0] is not None
        and all(candidate == configured_roots[0] for candidate in configured_roots)
        else Path(os.path.commonpath([source.parent for source in sources]))
    )
    relative_resources: dict[Path, Path] = {}
    for source, reference in references:
        parsed = urlsplit(reference)
        if parsed.scheme or parsed.netloc or not parsed.path:
            continue
        raw_path = unquote(parsed.path)
        if raw_path.startswith("/") or PurePosixPath(raw_path).suffix.lower() in MARKDOWN_SUFFIXES:
            continue
        candidate = Path(os.path.abspath(source.parent / raw_path))
        linked = candidate.resolve()
        if linked.is_file():
            relative_resources[candidate] = linked

    if relative_resources:
        root = Path(os.path.commonpath([root, *relative_resources]))

    resources: dict[Path, Path] = {}
    for source, reference in references:
        parsed = urlsplit(reference)
        if parsed.scheme or parsed.netloc or not parsed.path:
            continue
        raw_path = unquote(parsed.path)
        if PurePosixPath(raw_path).suffix.lower() in MARKDOWN_SUFFIXES:
            continue
        candidate = (
            root / raw_path.lstrip("/")
            if raw_path.startswith("/")
            else source.parent / raw_path
        )
        link_path = Path(os.path.abspath(candidate))
        linked = link_path.resolve()
        if linked.is_file():
            resources[link_path] = linked

    resolved_root = root.resolve()
    staged_resources = []
    for path, target in resources.items():
        try:
            target.relative_to(resolved_root)
        except ValueError:
            continue
        staged_resources.append((path.relative_to(root), target))
    staged_resources.sort(key=lambda item: item[0].as_posix())
    return root, staged_resources


def _prepare_single_file(source: Path, destination: Path) -> None:
    destination.mkdir(parents=True)
    root, resources = _local_resources([source])
    source_relative = source.relative_to(root)
    source_copy = destination / source_relative
    source_copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, source_copy)
    for relative, linked in resources:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(linked, target)

    config = source.parent / "doc-forge.toml"
    if config.is_file():
        shutil.copy2(config, destination / config.name)
    else:
        (destination / "doc-forge.toml").write_text('language = "zh-CN"\n', encoding="utf-8")


def _prepare_multiple_files(
    sources: Sequence[Path], destination: Path, title: str, author: str
) -> None:
    """Stage selected chapters and their local resources in the supplied order."""
    shared_root, resources = _local_resources(sources)
    destination.mkdir(parents=True)
    chapter_paths: list[str] = []
    for source in sources:
        relative = source.relative_to(shared_root)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        chapter_paths.append(PurePosixPath(relative.as_posix()).as_posix())

    for relative, resolved in resources:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(resolved, target)

    # JSON string literals are valid TOML basic strings and safely escape paths.
    config = [
        f"title = {json.dumps(title, ensure_ascii=False)}",
        f"author = {json.dumps(author, ensure_ascii=False)}",
        'language = "zh-CN"',
        "nav_order = [",
        *(f"  {json.dumps(path, ensure_ascii=False)}," for path in chapter_paths),
        "]",
    ]
    (destination / "doc-forge.toml").write_text("\n".join(config) + "\n", encoding="utf-8")


def export_epub(
    source: Path | Sequence[Path],
    output: Path,
    title: str | None = None,
    author: str | None = None,
) -> tuple[Path, list[str]]:
    """Build an EPUB from a handbook folder or one or more Markdown files."""
    sources = (
        [Path(source).resolve()]
        if isinstance(source, (str, Path))
        else [Path(item).resolve() for item in source]
    )
    if not sources:
        raise ValueError("至少需要一个 Markdown 文档")
    output = Path(output).resolve()
    source = sources[0]
    if len(sources) == 1 and source.is_dir():
        is_directory = True
    else:
        is_directory = False
        for item in sources:
            if not item.is_file() or item.suffix.lower() not in MARKDOWN_SUFFIXES:
                raise ValueError(f"Markdown 文档不存在：{item}")
    if is_directory and not source.is_dir():
        raise ValueError(f"Markdown 文档目录不存在：{source}")
    if len(sources) > 1 and len(set(sources)) != len(sources):
        raise ValueError("Markdown 文档列表不能包含重复文件")
    if output.suffix.lower() != ".epub":
        raise ValueError("EPUB 输出路径必须以 .epub 结尾")
    if output in sources or (
        is_directory and (source in output.parents or output in source.parents)
    ):
        raise ValueError("EPUB 输出文件必须位于文档源目录之外")

    selected_title = title if title is not None else (
        _file_title(source) if not is_directory else source.name.replace("-", " ").replace("_", " ").title()
    )
    selected_author = author if author is not None else "未知作者"
    if not selected_title.strip() or not selected_author.strip():
        raise ValueError("书名和作者不能为空")

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".docforge-epub-", dir=output.parent) as temporary:
        work = Path(temporary)
        build = work / "build"
        build_source = source
        if not is_directory:
            build_source = work / "source"
            if len(sources) == 1:
                _prepare_single_file(source, build_source)
            else:
                _prepare_multiple_files(sources, build_source, selected_title, selected_author)
        messages = publish(build_source, build, ("epub",), selected_title, selected_author, None, "A4")
        generated = next(build.glob("*.epub"))
        generated.replace(output)
    warnings = [
        message
        for message in messages
        if not message.startswith("Built portable EPUB in ")
    ]
    return output, warnings
