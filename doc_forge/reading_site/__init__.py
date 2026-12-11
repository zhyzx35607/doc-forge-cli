"""生成可通过 ``file://`` 打开的中文 Markdown 离线阅读站。"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import warnings
from pathlib import Path
from urllib.parse import quote

from doc_forge.render import (
    MARKDOWN_SUFFIXES,
    Page,
    _inline_text,
    _make_markdown,
    _plain_text,
    _rewrite_local_links,
    _set_heading_ids,
)

_ASSET_DIR = Path(__file__).parent
_STATIC_DIR = "_reading_site"


def _display_name(path: Path) -> str:
    value = path.stem.replace("_", " ").replace("-", " ").strip()
    return value or "文档"


def _href(path: Path, current: Path) -> str:
    return quote(Path(os.path.relpath(path, current.parent)).as_posix(), safe="/@:+-._~")


def _tree(pages: list[Page], current: Path, root: Path) -> str:
    """Render a compact file tree whose links work from every page."""
    tree: dict = {"folders": {}, "pages": []}
    for page in pages:
        node = tree
        for part in page.relative.parts[:-1]:
            node = node["folders"].setdefault(part, {"folders": {}, "pages": []})
        node["pages"].append(page)

    def descendants(node: dict) -> list[Page]:
        result = list(node["pages"])
        for child in node["folders"].values():
            result.extend(descendants(child))
        return result

    def render(node: dict) -> str:
        entries: list[tuple[str, str, object]] = []
        entries.extend((p.relative.as_posix().casefold(), "page", p) for p in node["pages"])
        for name, child in node["folders"].items():
            first = min((p.relative.as_posix().casefold() for p in descendants(child)), default=name.casefold())
            entries.append((first, "folder", (name, child)))
        rows: list[str] = []
        for _, kind, item in sorted(entries, key=lambda value: value[0]):
            if kind == "page":
                page = item
                active = ' aria-current="page"' if page.output == current else ""
                rows.append(
                    f'<li><a href="{_href(page.output, current)}"{active}>'
                    f'{html.escape(page.title)}</a></li>'
                )
            else:
                name, child = item
                rows.append(
                    f'<li class="folder"><span>{html.escape(_display_name(Path(name)))}</span>'
                    f'{render(child)}</li>'
                )
        return "<ul>" + "".join(rows) + "</ul>"

    return render(tree)


def _toc(page: Page) -> str:
    rows: list[str] = []
    for token_index, token in enumerate(page.tokens):
        if token.type != "heading_open":
            continue
        inline = page.tokens[token_index + 1] if token_index + 1 < len(page.tokens) else None
        if inline is None or inline.type != "inline":
            continue
        ident = token.meta.get("slug", "section")
        level = int(token.tag[1:]) if token.tag[1:].isdigit() else 1
        rows.append(
            f'<li data-level="{level}"><a href="#{quote(ident, safe="-._~")}">'
            f'{html.escape(_inline_text(inline))}</a></li>'
        )
    return "<ul>" + "".join(rows) + "</ul>" if rows else ""


def _sections(page: Page, markdown) -> list[dict[str, str]]:
    """Collect searchable heading sections, retaining nearby paragraph text."""
    sections: list[dict[str, str]] = []
    heading_indexes = [i for i, token in enumerate(page.tokens) if token.type == "heading_open"]
    for position, start in enumerate(heading_indexes):
        heading = page.tokens[start + 1] if start + 1 < len(page.tokens) else None
        if heading is None or heading.type != "inline":
            continue
        end = heading_indexes[position + 1] if position + 1 < len(heading_indexes) else len(page.tokens)
        chunk = page.tokens[start:end]
        text = _plain_text(markdown.renderer.render(chunk, markdown.options, {}))
        ident = page.tokens[start].meta.get("slug", "section")
        title = _inline_text(heading)
        sections.append({"id": ident, "title": title, "text": text})
    if not sections:
        text = page.body_text
        if text:
            sections.append({"id": "", "title": page.title, "text": text})
    return sections


def _fallback_template() -> str:
    return """<!doctype html><html lang=\"zh-CN\"><meta charset=\"utf-8\"><title>{{TITLE}} · {{SITE_TITLE}}</title><link rel=\"stylesheet\" href=\"{{ASSET_PREFIX}}_reading_site/reading-site.css\"><script src=\"{{ASSET_PREFIX}}_reading_site/search-index.js\" defer></script><script src=\"{{ASSET_PREFIX}}_reading_site/reading-site.js\" defer></script><body data-site-root=\"{{ASSET_PREFIX}}\"><header><a href=\"{{ASSET_PREFIX}}index.html\">{{SITE_TITLE}}</a><input id=\"site-search\" type=\"search\" placeholder=\"搜索文档、段落…\"></header><aside>{{TREE}}</aside><main><article>{{CONTENT}}</article><nav>{{TOC}}</nav></main><section id=\"search-panel\" hidden><p id=\"search-status\"></p><ol id=\"search-results\"></ol><p id=\"search-empty\"></p></section><div id=\"search-backdrop\" hidden></div></body></html>"""


def _load_template() -> str:
    template = _ASSET_DIR / "template.html"
    return template.read_text(encoding="utf-8") if template.is_file() else _fallback_template()


def _copy_assets(static: Path) -> None:
    static.mkdir(parents=True, exist_ok=True)
    for name in ("reading-site.css", "reading-site.js"):
        source = _ASSET_DIR / name
        if source.is_file():
            shutil.copy2(source, static / name)
        elif name.endswith(".css"):
            (static / name).write_text("body{font:16px sans-serif;margin:2rem}.content img{max-width:100%}", encoding="utf-8")
        else:
            (static / name).write_text("", encoding="utf-8")


def _search_script(pages: list[Page]) -> str:
    data = {
        "pages": [
            {
                "title": page.title,
                "path": page.output.relative_to(page.output.parents[0]).as_posix(),
                "sections": page._sections,  # type: ignore[attr-defined]
            }
            for page in pages
        ]
    }
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f"window.DOC_FORGE_SEARCH={payload};\n"


def build_reading_site(source: Path, output: Path, title: str | None = None) -> Path:
    """将 Markdown 文档目录生成静态阅读站，返回输出首页路径。

    输出目录中的 HTML、图片和其它静态文件均可直接通过 ``file://`` 打开，
    搜索索引由普通 JavaScript 预加载，不需要本地服务器或联网。
    """
    source = Path(source).resolve()
    output = Path(output).resolve()
    if not source.is_dir():
        raise ValueError(f"Markdown 文档目录不存在：{source}")
    if source == output or source in output.parents or output in source.parents or output == output.parent:
        raise ValueError("输出目录必须与 Markdown 文档目录分开")

    files = sorted(
        (
            path for path in source.rglob("*")
            if path.is_file() and path.suffix.lower() in MARKDOWN_SUFFIXES and ".git" not in path.relative_to(source).parts
        ),
        key=lambda path: path.relative_to(source).as_posix().casefold(),
    )
    if not files:
        raise ValueError(f"目录中没有 Markdown 文档：{source}")
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    # 复制图片、字体和其它本地资源，保持与源目录相同的相对路径。
    ignored = {"doc-forge.toml", ".doc-forge-api-reference.json"}
    for path in source.rglob("*"):
        relative = path.relative_to(source)
        if not path.is_file() or path.suffix.lower() in MARKDOWN_SUFFIXES or path.name in ignored or ".git" in relative.parts:
            continue
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)

    markdown = _make_markdown("zh")
    pages: list[Page] = []
    for file in files:
        relative = file.relative_to(source)
        page_output = output / relative.with_suffix(".html")
        page = Page(file, relative, page_output, markdown.parse(file.read_text(encoding="utf-8")))
        page.title, page.headings = _set_heading_ids(page.tokens)
        page.title = page.title or _display_name(relative)
        pages.append(page)

    page_by_source = {page.source.resolve(): page for page in pages}
    link_warnings: list[str] = []
    for page in pages:
        _rewrite_local_links(page.tokens, page, source, output, page_by_source, link_warnings, "zh")
        page.body_html = markdown.renderer.render(page.tokens, markdown.options, {})
        page.body_text = _plain_text(page.body_html)
        page._sections = _sections(page, markdown)  # type: ignore[attr-defined]

    # 根目录 index.md（或 index.markdown）直接成为首页；否则创建可用的目录首页。
    root_index = next((p for p in pages if p.relative.parent == Path(".") and p.relative.stem.casefold() == "index"), None)
    if root_index is None:
        root_index = pages[0]
        index_output = output / "index.html"
        site_title = title or source.name.replace("-", " ").replace("_", " ").title() or "离线文档"
        body = '<h1>文档目录</h1><p>请选择左侧文档开始阅读。</p>'
        page = Page(source / "index.md", Path("index.md"), index_output, [], title="文档目录", headings=set(), body_html=body, body_text=body)
        page._sections = [{"id": "", "title": "文档目录", "text": "文档目录"}]  # type: ignore[attr-defined]
        pages.insert(0, page)
    else:
        index_output = root_index.output
    site_title = title or source.name.replace("-", " ").replace("_", " ").title() or "离线文档"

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
    search_pages = []
    for page in pages:
        path = page.output.relative_to(output).as_posix()
        search_pages.append({"title": page.title, "path": path, "sections": page._sections})  # type: ignore[attr-defined]
    payload = json.dumps({"pages": search_pages}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    (static / "search-index.js").write_text(f"window.DOC_FORGE_SEARCH={payload};\n", encoding="utf-8")
    for warning in dict.fromkeys(link_warnings):
        warnings.warn(warning, UserWarning, stacklevel=2)
    return index_output


# Friendly aliases for integrations that used export_* naming.
export_reading_site = build_reading_site
export_site = build_reading_site

__all__ = ["build_reading_site", "export_reading_site", "export_site"]
