"""Export a Markdown handbook or document directly as an EPUB 3 file."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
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


def _local_resources(source: Path) -> tuple[Path, list[tuple[Path, Path]]]:
    """Return linked local files, preserving paths from their shared root."""
    markdown = MarkdownIt("default", {"html": True})
    tokens = markdown.parse(source.read_text(encoding="utf-8"))
    references: list[str] = []
    pending = list(tokens)
    while pending:
        token = pending.pop()
        if token.children:
            pending.extend(token.children)
        if token.type == "image":
            value = token.attrGet("src")
            if value:
                references.append(value)
        elif token.type == "link_open":
            value = token.attrGet("href")
            if value:
                references.append(value)
        elif token.type in {"html_inline", "html_block"}:
            references.extend(match.group(2) for match in _HTML_RESOURCE.finditer(token.content))

    resources: dict[Path, Path] = {}
    for reference in references:
        parsed = urlsplit(reference)
        if parsed.scheme or parsed.netloc or not parsed.path:
            continue
        raw_path = unquote(parsed.path)
        if PurePosixPath(raw_path).suffix.lower() in MARKDOWN_SUFFIXES:
            continue
        candidate = (
            source.parent / raw_path.lstrip("/")
            if raw_path.startswith("/")
            else source.parent / raw_path
        )
        link_path = Path(os.path.abspath(candidate))
        linked = link_path.resolve()
        if linked.is_file():
            resources[link_path] = linked

    root = Path(os.path.commonpath([source.parent, *resources]))
    resolved_root = root.resolve()
    relative_resources = []
    for path, target in resources.items():
        try:
            target.relative_to(resolved_root)
        except ValueError:
            continue
        relative_resources.append((path.relative_to(root), target))
    relative_resources.sort(key=lambda item: item[0].as_posix())
    return root, relative_resources


def _prepare_single_file(source: Path, destination: Path) -> None:
    destination.mkdir(parents=True)
    root, resources = _local_resources(source)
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


def export_epub(
    source: Path,
    output: Path,
    title: str | None = None,
    author: str | None = None,
) -> tuple[Path, list[str]]:
    """Build an EPUB from a handbook folder or one Markdown file."""
    source = Path(source).resolve()
    output = Path(output).resolve()
    if not source.is_dir() and not (
        source.is_file() and source.suffix.lower() in MARKDOWN_SUFFIXES
    ):
        raise ValueError(f"Markdown 文档不存在：{source}")
    if output.suffix.lower() != ".epub":
        raise ValueError("EPUB 输出路径必须以 .epub 结尾")
    if source == output or (source.is_dir() and (source in output.parents or output in source.parents)):
        raise ValueError("EPUB 输出文件必须位于文档源目录之外")

    selected_title = title if title is not None else (
        _file_title(source) if source.is_file() else source.name.replace("-", " ").replace("_", " ").title()
    )
    selected_author = author if author is not None else "未知作者"
    if not selected_title.strip() or not selected_author.strip():
        raise ValueError("书名和作者不能为空")

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".docforge-epub-", dir=output.parent) as temporary:
        work = Path(temporary)
        build = work / "build"
        build_source = source
        if source.is_file():
            build_source = work / "source"
            _prepare_single_file(source, build_source)
        messages = publish(build_source, build, ("epub",), selected_title, selected_author, None, "A4")
        generated = next(build.glob("*.epub"))
        generated.replace(output)
    warnings = [
        message
        for message in messages
        if not message.startswith("Built portable EPUB in ")
    ]
    return output, warnings
