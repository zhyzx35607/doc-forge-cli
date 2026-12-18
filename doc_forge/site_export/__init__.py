"""Export a Markdown directory as a small offline documentation site."""

from __future__ import annotations

import html
import os
import shutil
import warnings
from pathlib import Path
from urllib.parse import quote

from doc_forge.render import (
    MARKDOWN_SUFFIXES,
    Page,
    _make_markdown,
    _rewrite_local_links,
    _set_heading_ids,
)


def _display_name(value: str) -> str:
    return value.replace("_", " ").replace("-", " ").strip().title() or value


def _page_href(page: Page, current: Path) -> str:
    relative = Path(os.path.relpath(page.output, current.parent)).as_posix()
    return quote(relative, safe="/@:+-._~")


def _navigation(pages: list[Page], current: Path, home_href: str) -> str:
    tree: dict = {"folders": {}, "pages": []}
    for page in pages:
        node = tree
        for folder in page.relative.parts[:-1]:
            node = node["folders"].setdefault(folder, {"folders": {}, "pages": []})
        node["pages"].append(page)

    def render(node: dict) -> str:
        rows = []
        entries: list[tuple[str, str, object]] = []
        entries.extend((page.relative.as_posix().casefold(), "page", page) for page in node["pages"])
        entries.extend((min(page.relative.as_posix().casefold() for page in _descendants(folder)), "folder", (name, folder)) for name, folder in node["folders"].items())
        for _, kind, item in sorted(entries, key=lambda entry: entry[0]):
            if kind == "page":
                page = item
                active = ' aria-current="page"' if page.output == current else ""
                href = _page_href(page, current)
                rows.append(f'<li><a href="{href}"{active}>{html.escape(page.title)}</a></li>')
            else:
                name, folder = item
                rows.append(f'<li class="folder"><span>{html.escape(_display_name(name))}</span>{render(folder)}</li>')
        return "<ul>" + "".join(rows) + "</ul>"

    return (
        f'<a class="home-link" href="{quote(home_href, safe="/@:+-._~")}">首页</a>'
        + render(tree)
    )


def _descendants(node: dict) -> list[Page]:
    pages = list(node["pages"])
    for folder in node["folders"].values():
        pages.extend(_descendants(folder))
    return pages


def _site_shell(title: str, page_title: str, body: str, navigation: str, stylesheet: str, home_href: str) -> str:
    return f'''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(page_title)} · {html.escape(title)}</title>
  <link rel="stylesheet" href="{html.escape(stylesheet, quote=True)}">
</head>
<body>
  <header class="topbar"><a class="brand" href="{html.escape(home_href, quote=True)}">{html.escape(title)}</a><a href="{html.escape(home_href, quote=True)}">首页</a></header>
  <div class="layout">
    <aside class="sidebar"><nav aria-label="文档目录">{navigation}</nav></aside>
    <main class="content">{body}</main>
  </div>
</body>
</html>
'''


_STYLE = """*{box-sizing:border-box}body{margin:0;color:#263244;background:#f5f7fa;font:16px/1.7 system-ui,-apple-system,"Segoe UI",sans-serif}.topbar{height:60px;padding:0 24px;display:flex;align-items:center;justify-content:space-between;background:#fff;border-bottom:1px solid #e0e6ed}.topbar a{color:#315b83;text-decoration:none}.brand{font-weight:700;color:#23364d!important}.layout{max-width:1200px;margin:0 auto;display:grid;grid-template-columns:260px minmax(0,1fr);gap:28px;padding:28px 20px}.sidebar{align-self:start;position:sticky;top:20px;max-height:calc(100vh - 40px);overflow:auto;background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:16px}.sidebar ul{list-style:none;margin:0;padding-left:16px}.sidebar>nav>ul{padding-left:0}.sidebar li{margin:5px 0}.sidebar a,.home-link{color:#315b83;text-decoration:none}.sidebar a[aria-current=page]{font-weight:700;color:#162d46}.home-link{display:block;font-weight:700;margin-bottom:12px}.folder>span{font-weight:600;color:#586779}.content{min-width:0;background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:34px 42px;overflow-wrap:anywhere}.content h1,.content h2,.content h3{line-height:1.3;color:#22364d}.content h1{margin-top:0}.content a{color:#2867a4}.content img{max-width:100%;height:auto}.content pre{overflow:auto;padding:16px;background:#f1f4f8;border-radius:6px}.content blockquote{margin-left:0;padding-left:16px;border-left:3px solid #b9c9d9;color:#5a6877}.page-turn{display:flex;justify-content:space-between;gap:16px;margin-top:40px;padding-top:20px;border-top:1px solid #e4e9ef}.page-turn a{max-width:48%;text-decoration:none}.page-turn .next{text-align:right;margin-left:auto}.page-turn .disabled{color:#a1aab5}@media(max-width:760px){.layout{display:block;padding:14px}.sidebar{position:static;max-height:none;margin-bottom:14px}.content{padding:24px 20px}.topbar{padding:0 16px}}"""


def export_site(source: Path, output: Path) -> Path:
    """Generate an offline site from every Markdown file below ``source``.

    Markdown pages retain their source-relative paths in the generated site.
    A root ``index.md`` serves as the site home; without one, a landing page is
    generated at ``index.html``. Local links and static files retain their
    relative paths.
    """
    source = Path(source).resolve()
    output = Path(output)
    if output.is_symlink():
        raise ValueError(f"输出目录不能是符号链接：{output}")
    output = output.resolve()
    if not source.exists():
        raise ValueError(f"Markdown 源目录不存在：{source}")
    if not source.is_dir():
        raise ValueError(f"Markdown 输入路径不是目录：{source}")
    if source == output or source in output.parents or output in source.parents or output == output.parent:
        raise ValueError("输出目录必须与 Markdown 源目录分开，且不能互相包含")
    if output.exists() and not output.is_dir():
        raise ValueError(f"输出路径不是目录：{output}")
    for parent in output.parents:
        if parent.exists() and not parent.is_dir():
            raise ValueError(f"输出目录的上级路径不是目录：{parent}")

    source_files = [
        path for path in source.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(source).parts
    ]
    markdown_files = sorted(
        (path for path in source_files if path.suffix.lower() in MARKDOWN_SUFFIXES),
        key=lambda path: (
            not (
                path.relative_to(source).parent == Path(".")
                and path.stem.casefold() == "index"
            ),
            path.relative_to(source).as_posix().casefold(),
        ),
    )
    if not markdown_files:
        raise ValueError(f"目录中未找到 Markdown 文件：{source}")

    ignored = {"doc-forge.toml", ".doc-forge-api-reference.json"}
    asset_files = [
        path for path in source_files
        if path.suffix.lower() not in MARKDOWN_SUFFIXES and path.name not in ignored
    ]
    relative_outputs = [path.relative_to(source).with_suffix(".html") for path in markdown_files]
    if not any(path.parent == Path(".") and path.stem.casefold() == "index" for path in relative_outputs):
        relative_outputs.append(Path("index.html"))
    relative_outputs.extend(path.relative_to(source) for path in asset_files)

    # Check every destination before replacing an existing site, including
    # parent directories needed by static resources and the generated home.
    output_files: set[str] = set()
    output_directories: set[str] = set()
    for relative in relative_outputs:
        key = relative.as_posix().casefold()
        parents = {parent.as_posix().casefold() for parent in relative.parents if parent != Path(".")}
        if key in output_files or key in output_directories or parents & output_files:
            raise ValueError(f"站点输出路径冲突，请调整源文件或目录名称：{relative.as_posix()}")
        output_files.add(key)
        output_directories.update(parents)

    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    for path in asset_files:
        relative = path.relative_to(source)
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)

    markdown = _make_markdown("zh")
    pages: list[Page] = []
    root_index: Page | None = None
    for file in markdown_files:
        relative = file.relative_to(source)
        tokens = markdown.parse(file.read_text(encoding="utf-8"))
        heading, headings = _set_heading_ids(tokens)
        output_page = output / relative.with_suffix(".html")
        if relative.parent == Path(".") and relative.stem.casefold() == "index":
            output_page = output / "index.html"
        page = Page(
            source=file,
            relative=relative,
            output=output_page,
            tokens=tokens,
            title=heading or _display_name(relative.stem),
            headings=headings,
        )
        pages.append(page)
        if relative.parent == Path(".") and relative.stem.casefold() == "index":
            root_index = page

    page_by_source = {page.source.resolve(): page for page in pages}
    link_warnings: list[str] = []
    for page in pages:
        _rewrite_local_links(page.tokens, page, source, output, page_by_source, link_warnings, locale="zh")
        page.body_html = markdown.renderer.render(page.tokens, markdown.options, {})

    title = _display_name(source.name) or "离线文档"
    stylesheet_directory = Path("_docforge")
    suffix = 1
    while stylesheet_directory.as_posix().casefold() in output_files:
        stylesheet_directory = Path(f"_docforge-{suffix}")
        suffix += 1
    stylesheet_path = stylesheet_directory / "site.css"
    suffix = 1
    while stylesheet_path.as_posix().casefold() in output_files or stylesheet_path.as_posix().casefold() in output_directories:
        stylesheet_path = stylesheet_directory / f"site-{suffix}.css"
        suffix += 1
    stylesheet_output = output / stylesheet_path
    stylesheet_output.parent.mkdir(parents=True, exist_ok=True)
    stylesheet_output.write_text(_STYLE, encoding="utf-8")
    home = output / "index.html"
    for index, page in enumerate(pages):
        page.output.parent.mkdir(parents=True, exist_ok=True)
        stylesheet = Path(os.path.relpath(stylesheet_output, page.output.parent)).as_posix()
        home_href = Path(os.path.relpath(home, page.output.parent)).as_posix()
        navigation = _navigation(pages, page.output, home_href)
        previous = pages[index - 1] if index else None
        following = pages[index + 1] if index + 1 < len(pages) else None
        previous_link = (
            f'<a class="previous" rel="prev" href="{_page_href(previous, page.output)}">← 上一篇：{html.escape(previous.title)}</a>'
            if previous else '<span class="disabled">← 上一篇</span>'
        )
        next_link = (
            f'<a class="next" rel="next" href="{_page_href(following, page.output)}">下一篇：{html.escape(following.title)} →</a>'
            if following else '<span class="next disabled">下一篇 →</span>'
        )
        body = page.body_html + f'<nav class="page-turn" aria-label="页面导航">{previous_link}{next_link}</nav>'
        page.output.write_text(_site_shell(title, page.title, body, navigation, stylesheet, home_href), encoding="utf-8")

    if root_index is None:
        landing_title = f"{title} 文档"
        landing_body = (
            f'<p class="eyebrow">离线文档</p><h1>{html.escape(landing_title)}</h1>'
            f'<p>共 {len(pages)} 篇文档，可通过左侧目录浏览。</p><ul class="contents">'
            + "".join(
                f'<li><a href="{quote(page.output.relative_to(output).as_posix(), safe="/@:+-._~")}">{html.escape(page.title)}</a></li>'
                for page in pages
            )
            + "</ul>"
        )
        home_navigation = _navigation(pages, home, "index.html")
        home_stylesheet = Path(os.path.relpath(stylesheet_output, home.parent)).as_posix()
        home.write_text(_site_shell(title, landing_title, landing_body, home_navigation, home_stylesheet, "index.html"), encoding="utf-8")

    if link_warnings:
        warnings.warn("\n".join(link_warnings), UserWarning, stacklevel=2)
    return home


__all__ = ["export_site"]
