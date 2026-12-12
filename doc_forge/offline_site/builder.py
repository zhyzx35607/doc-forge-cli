"""构建可通过 ``file://`` 打开的 Markdown 离线阅读站。

模块只负责把文档转换为静态页面；命令行入口和页面资源由同包的其它模块维护。
生成的页面不请求网络，搜索索引是普通 JavaScript 文件，可直接双击首页使用。
"""

from __future__ import annotations

import html
import json
import os
import shutil
import warnings
from pathlib import Path
from urllib.parse import quote, urlsplit

from doc_forge.render import (
    MARKDOWN_SUFFIXES,
    Page,
    _inline_text,
    _make_markdown,
    _plain_text,
    _rewrite_local_links,
    _set_heading_ids,
    _local_target,
)
from doc_forge.reading_site import _display_name, _sections, _toc, _tree

_ASSET_DIR = Path(__file__).parent / "assets"
_STATIC_DIR = "_offline_site"


def _fallback_template() -> str:
    """资源未安装时仍生成一个可读的最小页面。

    正常安装会从 ``offline_site/assets/template.html`` 读取完整模板；回退模板
    让源码检出后直接运行构建命令也能得到可用页面。
    """
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>{{TITLE}} · {{SITE_TITLE}}</title>'
        '<link rel="stylesheet" href="{{ASSET_PREFIX}}_offline_site/offline-site.css">'
        '</head><body data-site-root="{{ASSET_PREFIX}}"><header>'
        '<a href="{{ASSET_PREFIX}}index.html">{{SITE_TITLE}}</a>'
        '<label for="site-search">搜索</label><input id="site-search" type="search" '
        'placeholder="搜索文档、段落…"></header><aside>{{TREE}}</aside>'
        '<main><article>{{CONTENT}}</article><nav>{{TOC}}</nav></main>'
        '<section id="search-panel" hidden><p id="search-status"></p>'
        '<ol id="search-results"></ol><p id="search-empty"></p></section>'
        '<div id="search-backdrop" hidden></div>'
        '<script src="{{ASSET_PREFIX}}_offline_site/search-index.js" defer></script>'
        '<script src="{{ASSET_PREFIX}}_offline_site/offline-site.js" defer></script>'
        '</body></html>'
    )


def _load_template() -> str:
    template = _ASSET_DIR / "template.html"
    return template.read_text(encoding="utf-8") if template.is_file() else _fallback_template()


def _copy_assets(static: Path) -> None:
    static.mkdir(parents=True, exist_ok=True)
    fallback_css = (
        "body{font:16px/1.6 system-ui,sans-serif;max-width:72rem;margin:auto;padding:1rem}"
        "img{max-width:100%;height:auto}pre{overflow:auto;background:#f4f4f4;padding:1rem}"
    )
    fallback_js = ""
    for name, fallback in (("offline-site.css", fallback_css), ("offline-site.js", fallback_js)):
        source = _ASSET_DIR / name
        if source.is_file():
            shutil.copy2(source, static / name)
        else:
            (static / name).write_text(fallback, encoding="utf-8")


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
        attr = "src" if token.type == "image" else "href" if token.type == "link_open" else None
        if not attr:
            continue
        href = token.attrGet(attr)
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


def _search_script(pages: list[Page], output: Path) -> str:
    data = {
        "pages": [
            {
                "title": page.title,
                "path": quote(page.output.relative_to(output).as_posix(), safe="/@:+-._~"),
                "sections": page._sections,  # type: ignore[attr-defined]
            }
            for page in pages
        ]
    }
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f"window.DOC_FORGE_SEARCH={payload};\n"


def build_offline_site(source: Path, output: Path, title: str | None = None) -> Path:
    """将 Markdown 目录构建为自包含离线站，返回生成的 ``index.html`` 路径."""
    source = Path(source).resolve()
    output = Path(output).resolve()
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
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    markdown = _make_markdown("zh")
    pages: list[Page] = []
    for file in files:
        relative = file.relative_to(source)
        page_output = output / relative.with_suffix(".html")
        page = Page(file, relative, page_output, markdown.parse(file.read_text(encoding="utf-8")))
        page.title, page.headings = _set_heading_ids(page.tokens)
        page.title = page.title or _display_name(relative)
        pages.append(page)

    # 收集并复制文档实际引用的图片/附件，再改写链接为站内相对路径。
    assets: set[Path] = set()
    for page in pages:
        assets.update(_referenced_assets(page, source))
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

    template = _load_template()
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
        for marker, value in replacements.items():
            rendered = rendered.replace(marker, value)
        page.output.write_text(rendered, encoding="utf-8")

    static = output / _STATIC_DIR
    _copy_assets(static)
    (static / "search-index.js").write_text(_search_script(pages, output), encoding="utf-8")
    for warning in dict.fromkeys(link_warnings):
        warnings.warn(warning, UserWarning, stacklevel=2)
    return index_output


__all__ = ["build_offline_site"]
