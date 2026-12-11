"""Export a Markdown handbook or document directly as an EPUB 3 file."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import tomllib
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
            if child.type in {"text", "code_inline", "image"}
        ).strip()
        if title:
            return title
    return source.stem.replace("-", " ").replace("_", " ").strip().title() or "文档"


def _source_root(sources: Sequence[Path]) -> Path:
    common = Path(os.path.commonpath([source.parent for source in sources]))
    return next(
        (parent for parent in (common, *common.parents) if (parent / "doc-forge.toml").is_file()),
        common,
    )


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

    root = _source_root(sources)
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


def _prepare_files(
    sources: Sequence[Path], destination: Path, config: dict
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
    lines = [
        "nav_order = [",
        *(f"  {json.dumps(path, ensure_ascii=False)}," for path in chapter_paths),
        "]",
    ]
    for key in ("language", "version"):
        if key in config:
            value = config[key]
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"配置项 {key} 必须是非空文本")
            lines.append(f"{key} = {json.dumps(value, ensure_ascii=False)}")
    (destination / "doc-forge.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")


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
    if len(sources) > 1 and len(set(sources)) != len(sources):
        raise ValueError("Markdown 文档列表不能包含重复文件")
    if output.suffix.lower() != ".epub":
        raise ValueError("EPUB 输出路径必须以 .epub 结尾")
    if output in sources or (
        is_directory and (source in output.parents or output in source.parents)
    ):
        raise ValueError("EPUB 输出文件必须位于文档源目录之外")

    config_root = source if is_directory else _source_root(sources)
    config_path = config_root / "doc-forge.toml"
    config = {}
    if config_path.is_file():
        try:
            config = tomllib.loads(config_path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as error:
            raise ValueError(f"文档配置格式错误：{config_path}") from error
    if title is None:
        selected_title = (
            config.get("title", source.name.replace("-", " ").replace("_", " ").title())
            if is_directory else _file_title(source)
        )
    else:
        selected_title = title
    selected_author = author if author is not None else config.get("author", "未知作者")
    for value, label in ((selected_title, "书名"), (selected_author, "作者")):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{label}必须是非空文本")
    selected_title = selected_title.strip()
    selected_author = selected_author.strip()

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".docforge-epub-", dir=output.parent) as temporary:
        work = Path(temporary)
        build = work / "build"
        build_source = source
        if not is_directory:
            build_source = work / "source"
            _prepare_files(sources, build_source, config)
        messages = publish(
            build_source, build, ("epub",), selected_title, selected_author, None, "A4",
            language="zh-CN",
        )
        generated = next(build.glob("*.epub"))
        generated.replace(output)
    warnings = [
        message
        for message in messages
        if not message.startswith("Built portable EPUB in ")
    ]
    return output, warnings
