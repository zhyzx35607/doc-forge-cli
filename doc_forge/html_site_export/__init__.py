"""Build a Chinese, offline HTML reading site from Markdown."""

from __future__ import annotations

import html
import shutil
import tempfile
import warnings
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from markdown_it import MarkdownIt

from doc_forge.render import MARKDOWN_SUFFIXES, build_site


def _linked_files(document: Path, root: Path) -> tuple[set[Path], set[Path]]:
    markdown = MarkdownIt("default", {"html": True})
    documents: set[Path] = set()
    assets: set[Path] = set()
    pending = [document.resolve()]
    root = root.resolve()

    while pending:
        current = pending.pop()
        if current in documents:
            continue
        documents.add(current)
        tokens = markdown.parse(current.read_text(encoding="utf-8"))
        nested = list(tokens)
        while nested:
            token = nested.pop()
            if token.children:
                nested.extend(token.children)
            attribute = "src" if token.type == "image" else "href" if token.type == "link_open" else None
            href = token.attrGet(attribute) if attribute else None
            if not href:
                continue
            parsed = urlsplit(href)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            raw_path = unquote(parsed.path)
            target = (root / raw_path.lstrip("/")) if raw_path.startswith("/") else (current.parent / raw_path)
            target = target.resolve()
            try:
                target.relative_to(root)
            except ValueError:
                continue
            if target.is_dir():
                target = next(
                    (target / name for name in ("index.md", "README.md", "readme.md") if (target / name).is_file()),
                    target,
                )
            if not target.is_file():
                continue
            if target.suffix.lower() in MARKDOWN_SUFFIXES:
                if target not in documents:
                    pending.append(target)
            else:
                assets.add(target)

    return documents, assets


def _copy_single_document(source: Path, staging: Path) -> Path:
    documents, assets = _linked_files(source, source.parent)
    for path in documents | assets:
        target = staging / path.relative_to(source.parent)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    return staging / source.relative_to(source.parent)


def _write_index(output: Path, page: Path) -> Path:
    index = output / "index.html"
    if page == index:
        return index
    relative_page = quote(page.relative_to(output).as_posix(), safe="/-._~")
    escaped_page = html.escape(relative_page, quote=True)
    index.write_text(
        "<!doctype html>\n"
        '<html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<meta http-equiv="refresh" content="0;url={escaped_page}">'
        f"<title>文档阅读站点</title></head><body>"
        f'<p><a href="{escaped_page}">打开文档</a></p></body></html>\n',
        encoding="utf-8",
    )
    return index


def export_html_site(source: Path, output: Path) -> Path:
    """Export a Markdown file or directory and return the site entry page."""
    source = Path(source).resolve()
    output = Path(output).resolve()
    if not source.exists():
        raise ValueError(f"Markdown 输入不存在：{source}")
    if source.is_file() and source.suffix.lower() not in MARKDOWN_SUFFIXES:
        raise ValueError(f"输入文件不是 Markdown 文档：{source}")
    if not source.is_file() and not source.is_dir():
        raise ValueError(f"Markdown 输入必须是文件或目录：{source}")

    if source.is_dir():
        try:
            output.relative_to(source)
        except ValueError:
            pass
        else:
            raise ValueError("输出目录必须位于 Markdown 源目录之外")
        if source == output or source in output.parents or output == output.parent:
            raise ValueError("输出目录必须与 Markdown 源目录分开")
        title = source.name.replace("-", " ").replace("_", " ").title() or "离线文档"
        messages = build_site(source, output, title, locale="zh")
        pages = sorted(
            (
                output / path.relative_to(source).with_suffix(".html")
                for path in source.rglob("*")
                if path.is_file() and path.suffix.lower() in MARKDOWN_SUFFIXES
            ),
            key=lambda path: path.relative_to(output).as_posix().casefold(),
        )
        if not pages:
            raise ValueError(f"未找到 Markdown 文档：{source}")
        home = output / "index.html"
        root_index = next(
            (
                output / path.relative_to(source).with_suffix(".html")
                for path in source.iterdir()
                if path.is_file()
                and path.suffix.lower() in MARKDOWN_SUFFIXES
                and path.stem.casefold() == "index"
            ),
            None,
        )
        if root_index == home:
            entry = home
        else:
            readme = next(
                (
                    output / path.relative_to(source).with_suffix(".html")
                    for path in source.iterdir()
                    if path.is_file()
                    and path.suffix.lower() in MARKDOWN_SUFFIXES
                    and path.stem.casefold() == "readme"
                ),
                None,
            )
            entry = _write_index(output, root_index or readme or pages[0])
    else:
        if (
            output == output.parent
            or output == source.parent
            or output in source.parent.parents
        ):
            raise ValueError("输出目录不能覆盖 Markdown 源目录")
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".docforge-html-site-", dir=output.parent) as temporary:
            staging = Path(temporary)
            staged_source = _copy_single_document(source, staging)
            title = source.stem.replace("-", " ").replace("_", " ").title() or "离线文档"
            messages = build_site(staging, output, title, locale="zh")
            page = output / staged_source.relative_to(staging).with_suffix(".html")
            entry = _write_index(output, page)

    if messages:
        warnings.warn("\n".join(messages), UserWarning, stacklevel=2)
    return entry


__all__ = ["export_html_site"]
