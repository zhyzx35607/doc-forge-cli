"""构建可通过 ``file://`` 打开的 Markdown 离线阅读站。

模块只负责把文档转换为静态页面；命令行入口和页面资源由同包的其它模块维护。
生成的页面不请求网络，搜索索引是普通 JavaScript 文件，可直接双击首页使用。
"""

from __future__ import annotations

import html
import re
import shutil
import warnings
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urlsplit

from doc_forge.render import (
    MARKDOWN_SUFFIXES,
    Page,
    _make_markdown,
    _plain_text,
    _rewrite_local_links,
    _set_heading_ids,
    _local_target,
)
from doc_forge.reading_site import _display_name, _search_script, _sections, _toc, _tree

_ASSET_DIR = Path(__file__).parent / "assets"
_STATIC_DIR = "_offline_site"
_CSS_URL = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.I | re.S)


class _HtmlResources(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.references: list[str] = []
        self._in_style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        for name in ("href", "src", "poster"):
            value = attributes.get(name)
            if value:
                self.references.append(value)
        for candidate in (attributes.get("srcset") or "").split(","):
            reference = candidate.strip().split(maxsplit=1)
            if reference:
                self.references.append(reference[0])
        self.references.extend(match[1] for match in _CSS_URL.finditer(attributes.get("style") or ""))
        if tag == "style":
            self._in_style = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "style":
            self._in_style = False

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self.references.extend(match[1] for match in _CSS_URL.finditer(data))


def _iter_tokens(tokens: list):
    """Yield tokens recursively, including links/images inside inline tokens."""
    for token in tokens:
        yield token
        if token.children:
            yield from _iter_tokens(token.children)


def _referenced_assets(page: Page, source_root: Path) -> set[Path]:
    """Return local non-Markdown files referenced by a page.

    Only referenced files are copied into the generated site. This keeps unrelated
    source files (for example editor settings or credentials) out of a distributable
    offline bundle while retaining images and linked attachments.
    """
    assets: set[Path] = set()
    for token in _iter_tokens(page.tokens):
        if token.type in {"html_block", "html_inline"}:
            parser = _HtmlResources()
            parser.feed(token.content)
            parser.close()
            references = parser.references
        else:
            attr = "src" if token.type == "image" else "href" if token.type == "link_open" else None
            references = [token.attrGet(attr)] if attr else []
        for href in references:
            if not href:
                continue
            parsed = urlsplit(href)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            target, _, _ = _local_target(href, page.source, source_root)
            if target is None or target.suffix.lower() in MARKDOWN_SUFFIXES or not target.is_file():
                continue
            assets.add(target.resolve())
    return assets


def _copy_referenced_assets(assets: set[Path], source_root: Path, output_root: Path) -> None:
    for asset in assets:
        try:
            relative = asset.relative_to(source_root)
        except ValueError:
            continue
        destination = output_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(asset, destination)


def build_offline_site(source: Path, output: Path, title: str | None = None) -> Path:
    """将 Markdown 目录构建为自包含离线站，返回生成的 ``index.html`` 路径。"""
    source = Path(source).resolve()
    requested_output = Path(output)
    if requested_output.is_symlink():
        raise ValueError(f"输出目录不能是符号链接：{requested_output}")
    output = requested_output.resolve()
    if not source.is_dir():
        raise ValueError(f"Markdown 文档目录不存在：{source}")
    if source == output or source in output.parents or output in source.parents or output == output.parent:
        raise ValueError("输出目录必须与 Markdown 文档目录分开")

    files = sorted(
        (
            path
            for path in source.rglob("*")
            if path.is_file()
            and path.suffix.lower() in MARKDOWN_SUFFIXES
            and ".git" not in path.relative_to(source).parts
        ),
        key=lambda path: path.relative_to(source).as_posix().casefold(),
    )
    if not files:
        raise ValueError(f"目录中没有 Markdown 文档：{source}")
    output_sources: dict[Path, Path] = {}
    output_paths: dict[Path, Path] = {}
    for file in files:
        relative = file.relative_to(source)
        output_relative = relative.with_suffix(".html")
        if relative.parent == Path(".") and relative.stem.casefold() == "index":
            output_relative = Path("index.html")
        previous = output_sources.get(output_relative)
        if previous is not None:
            first = previous.relative_to(source).as_posix()
            second = relative.as_posix()
            raise ValueError(f"文档输出路径冲突：{first} 与 {second} 都将生成 {output_relative.as_posix()}")
        output_sources[output_relative] = file
        output_paths[file] = output_relative

    markdown = _make_markdown("zh")
    pages: list[Page] = []
    for file in files:
        relative = file.relative_to(source)
        output_relative = output_paths[file]
        page_output = output / output_relative
        page = Page(file, relative, page_output, markdown.parse(file.read_text(encoding="utf-8")))
        page.title, page.headings = _set_heading_ids(page.tokens)
        page.title = page.title or _display_name(relative)
        pages.append(page)

    assets: set[Path] = set()
    for page in pages:
        assets.update(_referenced_assets(page, source))
    generated_files = set(output_paths.values()) | {
        Path("index.html"),
        Path(_STATIC_DIR) / "offline-site.css",
        Path(_STATIC_DIR) / "offline-site.js",
        Path(_STATIC_DIR) / "search-index.js",
    }
    collisions = sorted(
        (
            asset.relative_to(source)
            for asset in assets
            if any(
                asset.relative_to(source) == generated
                or generated in asset.relative_to(source).parents
                for generated in generated_files
            )
        ),
        key=lambda path: path.as_posix(),
    )
    if collisions:
        names = "、".join(path.as_posix() for path in collisions)
        raise ValueError(f"静态资源与生成页面或站点文件路径冲突：{names}")

    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    _copy_referenced_assets(assets, source, output)

    page_by_source = {page.source.resolve(): page for page in pages}
    link_warnings: list[str] = []
    for page in pages:
        _rewrite_local_links(page.tokens, page, source, output, page_by_source, link_warnings, "zh")
        page.body_html = markdown.renderer.render(page.tokens, markdown.options, {})
        page.body_text = _plain_text(page.body_html, include_code=True)
        page._sections = _sections(page, markdown)  # type: ignore[attr-defined]

    # 根目录 index.md（或 index.markdown）直接作为首页；无 index 时补一个目录页。
    root_index = next(
        (p for p in pages if p.relative.parent == Path(".") and p.relative.stem.casefold() == "index"),
        None,
    )
    if root_index is None:
        index_output = output / "index.html"
        page = Page(
            source / "index.md",
            Path("index.md"),
            index_output,
            [],
            title="文档目录",
            headings=set(),
            body_html="<h1>文档目录</h1><p>请选择左侧文档开始阅读。</p>",
            body_text="文档目录",
        )
        page._sections = [{"id": "", "title": "文档目录", "text": "文档目录"}]  # type: ignore[attr-defined]
        pages.insert(0, page)
    else:
        index_output = root_index.output
    site_title = title or source.name.replace("-", " ").replace("_", " ").strip() or "离线文档"

    template = (_ASSET_DIR / "template.html").read_text(encoding="utf-8")
    for page in pages:
        page.output.parent.mkdir(parents=True, exist_ok=True)
        prefix = "../" * len(page.output.parent.relative_to(output).parts)
        rendered = template
        replacements = {
            "{{TITLE}}": html.escape(page.title),
            "{{SITE_TITLE}}": html.escape(site_title),
            "{{CONTENT}}": page.body_html,
            "{{TREE}}": _tree(pages, page.output, output),
            "{{TOC}}": _toc(page),
            "{{ASSET_PREFIX}}": prefix or "./",
        }
        rendered = re.sub(
            r"\{\{(?:TITLE|SITE_TITLE|CONTENT|TREE|TOC|ASSET_PREFIX)\}\}",
            lambda match: replacements[match[0]],
            rendered,
        )
        page.output.write_text(rendered, encoding="utf-8")

    static = output / _STATIC_DIR
    static.mkdir(parents=True, exist_ok=True)
    for name in ("offline-site.css", "offline-site.js"):
        shutil.copy2(_ASSET_DIR / name, static / name)
    (static / "search-index.js").write_text(_search_script(pages, output), encoding="utf-8")
    for warning in dict.fromkeys(link_warnings):
        warnings.warn(warning, UserWarning, stacklevel=2)
    return index_output


__all__ = ["build_offline_site"]
