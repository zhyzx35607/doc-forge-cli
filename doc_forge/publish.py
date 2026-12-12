"""Publish a Markdown handbook as HTML, PDF, and EPUB."""

from __future__ import annotations

import html
import posixpath
import re
import shutil
import tomllib
import uuid
import zipfile
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from pygments.formatters import HtmlFormatter

from doc_forge.render import MARKDOWN_SUFFIXES, build_site

_PAGE_SIZES = {
    "a3": "A3",
    "a4": "A4",
    "a5": "A5",
    "letter": "Letter",
    "legal": "Legal",
    "tabloid": "Tabloid",
}
_VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_MEDIA_TYPES = {
    ".css": "text/css",
    ".gif": "image/gif",
    ".html": "text/html",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
    ".js": "text/javascript",
    ".json": "application/json",
    ".otf": "font/otf",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".ttf": "font/ttf",
    ".txt": "text/plain",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".xml": "application/xml",
}


def _epub_href(path: str) -> str:
    """Encode a package-relative EPUB path as a valid URI reference."""
    return quote(path, safe="/@:+-._~")


def _load_publication_config(
    source: Path,
) -> tuple[list[str] | None, str | None, str | None]:
    config_path = source / "doc-forge.toml"
    if not config_path.is_file():
        return None, None, None
    with config_path.open("rb") as config_file:
        config = tomllib.load(config_file)
    nav_order = config.get("nav_order")
    if nav_order is not None and (
        not isinstance(nav_order, list) or any(not isinstance(item, str) for item in nav_order)
    ):
        raise ValueError(f"{config_path}：nav_order 必须是 Markdown 路径列表")
    version = config.get("version")
    if version is not None and (not isinstance(version, str) or not version.strip()):
        raise ValueError(f"{config_path}：version 必须是非空文本")
    language = config.get("language")
    if language is not None and (not isinstance(language, str) or not language.strip()):
        raise ValueError(f"{config_path}：language 必须是非空文本")
    return (
        nav_order,
        version.strip() if version else None,
        language.strip() if language else None,
    )


def _epub_language(language: str | None) -> str:
    normalized = (language or "en").strip().replace("_", "-")
    if normalized.casefold() == "zh":
        return "zh-CN"
    return normalized


def _epub_labels(language: str) -> dict[str, str]:
    return _EPUB_TEXT["zh-CN" if language.casefold().split("-")[0] == "zh" else "en"]


_EPUB_TEXT = {
    "en": {
        "embed_notice": "Interactive content is unavailable in this EPUB. "
        "Open the handbook in a web browser to use it.",
        "contents": "Contents",
        "cover": "Cover for",
        "source": "Source version",
    },
    "zh-CN": {
        "embed_notice": "此 EPUB 无法显示交互式内容。请在网页浏览器中打开手册以使用该功能。",
        "contents": "目录",
        "cover": "封面：",
        "source": "源版本",
    },
}


def _project_version() -> str:
    try:
        from importlib.metadata import PackageNotFoundError, version

        try:
            return version("doc-forge-cli")
        except PackageNotFoundError:
            project_file = Path(__file__).resolve().parent.parent / "pyproject.toml"
            if project_file.is_file():
                with project_file.open("rb") as source_file:
                    project = tomllib.load(source_file).get("project", {})
                value = project.get("version")
                if isinstance(value, str) and value:
                    return value
    except (OSError, tomllib.TOMLDecodeError):
        pass
    return "unknown"


def _ordered_markdown(source: Path, nav_order: list[str] | None) -> list[Path]:
    pages = sorted(
        (path for path in source.rglob("*") if path.is_file() and path.suffix.lower() in MARKDOWN_SUFFIXES),
        key=lambda path: path.relative_to(source).as_posix().casefold(),
    )
    order = {
        PurePosixPath(item.replace("\\", "/")).as_posix().lstrip("./"): rank
        for rank, item in enumerate(nav_order or [])
    }

    def rank(path: Path) -> tuple[int, str]:
        relative = path.relative_to(source).as_posix()
        stem = PurePosixPath(relative).with_suffix("").as_posix()
        return order.get(relative, order.get(stem, len(order))), relative.casefold()

    return sorted(pages, key=rank)


def _page_title(markup: str, fallback: str) -> str:
    match = re.search(r"<h1\b[^>]*>(.*?)</h1>", markup, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return fallback
    extractor = _TextParser()
    extractor.feed(match.group(1))
    return " ".join(" ".join(extractor.parts).split()) or fallback


class _TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_anchor = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a" and any(name == "class" and "heading-anchor" in (value or "").split() for name, value in attrs):
            self._skip_anchor = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._skip_anchor = False

    def handle_data(self, data: str) -> None:
        if not self._skip_anchor and data.strip():
            self.parts.append(data)


class _HeadingParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.headings: list[tuple[int, str, str]] = []
        self._level: int | None = None
        self._ident = ""
        self._text: list[str] = []
        self._skip_anchor = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if len(tag) == 2 and tag[0] == "h" and tag[1].isdigit() and self._level is None:
            self._level = int(tag[1])
            self._ident = next((value or "" for name, value in attrs if name == "id"), "")
            self._text = []
        if self._level is not None and tag == "a" and any(
            name == "class" and "heading-anchor" in (value or "").split() for name, value in attrs
        ):
            self._skip_anchor = True

    def handle_data(self, data: str) -> None:
        if self._level is not None and not self._skip_anchor:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._skip_anchor = False
        if self._level is not None and tag == f"h{self._level}":
            title = " ".join("".join(self._text).split())
            if self._ident and title:
                self.headings.append((self._level, self._ident, title))
            self._level = None


class _MarkupSerializer(HTMLParser):
    """Serialize generated handbook fragments as well-formed XHTML."""

    def __init__(
        self, transform: Callable[[str, str, str], str | None] | None = None
    ) -> None:
        super().__init__(convert_charrefs=True)
        self.transform = transform
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        rendered_attrs = []
        for name, value in attrs:
            if value is not None and self.transform:
                value = self.transform(tag, name, value)
            rendered_attrs.append(f'{name}="{html.escape(value if value is not None else name, quote=True)}"')
        ending = " />" if tag in _VOID_TAGS else ">"
        self.parts.append(f"<{tag} {' '.join(rendered_attrs)}{ending}" if rendered_attrs else f"<{tag}{ending}")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        rendered_attrs = []
        for name, value in attrs:
            if value is not None and self.transform:
                value = self.transform(tag, name, value)
            rendered_attrs.append(f'{name}="{html.escape(value if value is not None else name, quote=True)}"')
        suffix = f' {" ".join(rendered_attrs)}' if rendered_attrs else ""
        self.parts.append(f"<{tag}{suffix} />")

    def handle_endtag(self, tag: str) -> None:
        if tag not in _VOID_TAGS:
            self.parts.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        self.parts.append(html.escape(data, quote=False))

    def handle_comment(self, data: str) -> None:
        self.parts.append(f"<!--{data}-->")


class _EpubSerializer(_MarkupSerializer):
    """Keep book content readable when HTML embeds need a browser to run."""

    _EMBED_TAGS = frozenset({"embed", "iframe", "object", "script"})

    def __init__(
        self,
        transform: Callable[[str, str, str], str | None] | None = None,
        language: str = "en",
    ) -> None:
        super().__init__(transform)
        self._skipped: list[str] = []
        self.language = _epub_language(language)

    def _embed_notice(self) -> None:
        notice = _epub_labels(self.language)["embed_notice"]
        self.parts.append(f'<aside class="embed-notice"><p>{html.escape(notice)}</p></aside>')

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skipped:
            if tag not in _VOID_TAGS:
                self._skipped.append(tag)
            return
        if tag in self._EMBED_TAGS:
            self._embed_notice()
            if tag not in _VOID_TAGS:
                self._skipped.append(tag)
            return
        super().handle_starttag(tag, attrs)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skipped:
            return
        if tag in self._EMBED_TAGS:
            self._embed_notice()
            return
        super().handle_startendtag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if self._skipped:
            if tag in self._skipped:
                del self._skipped[self._skipped.index(tag):]
            return
        super().handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        if not self._skipped:
            super().handle_data(data)


def _serialize(markup: str, transform: Callable[[str, str, str], str | None] | None = None) -> str:
    parser = _MarkupSerializer(transform)
    parser.feed(markup)
    parser.close()
    return "".join(parser.parts)


def _content(markup: str) -> str:
    match = re.search(r'<main\b[^>]*>(.*?)<footer\b', markup, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        raise ValueError("生成的手册页面缺少正文区域")
    return match.group(1)


def _chapter_ids(page_files: list[Path], source: Path) -> dict[str, str]:
    return {
        path.relative_to(source).with_suffix(".html").as_posix(): f"chapter-{index:04d}"
        for index, path in enumerate(page_files, start=1)
    }


def _pdf_code_spacing(markup: str) -> str:
    def preserve_spacing(match: re.Match[str]) -> str:
        opening, content, closing = match.groups()
        if not re.search(r'\bclass="[^\"]*\bcodehilite\b[^\"]*"', opening):
            return match.group(0)
        content = re.sub(
            r'</span>(?:<span class="w">([ \t]+)</span>|([ \t]+))(?=<span\b)',
            lambda separator: f"{separator.group(1) or separator.group(2)}</span>",
            content,
        )
        return f"{opening}{content}{closing}"

    return re.sub(r"(<pre\b[^>]*>)(.*?)(</pre>)", preserve_spacing, markup, flags=re.DOTALL)


def _pdf_markup(
    site: Path,
    page_files: list[Path],
    source: Path,
    titles: dict[str, str],
    built_at: str,
    source_version: str,
    title: str,
    author: str,
    cover: Path | None,
    warnings: list[str],
) -> str:
    chapter_ids = _chapter_ids(page_files, source)
    document_pages: list[tuple[str, str, str, list[tuple[int, str, str]]]] = []
    for source_page in page_files:
        relative = source_page.relative_to(source).with_suffix(".html").as_posix()
        page_path = site / relative
        body = _content(page_path.read_text(encoding="utf-8"))
        current_parent = posixpath.dirname(relative)
        current_chapter = chapter_ids[relative]

        def transform(
            tag: str,
            name: str,
            value: str,
            *,
            relative: str = relative,
            current_parent: str = current_parent,
            current_chapter: str = current_chapter,
        ) -> str:
            if name == "id":
                return f"{current_chapter}--{value}"
            if name not in {"href", "src"}:
                return value
            parsed = urlsplit(value)
            if parsed.scheme or parsed.netloc:
                if name == "src" and tag == "img":
                    warnings.append(f"{relative}: remote image is not embedded in the offline PDF: {value}")
                    return "data:,"
                return value
            if not parsed.path:
                if name == "href" and parsed.fragment:
                    return f"#{current_chapter}--{unquote(parsed.fragment)}"
                return value
            target_rel = posixpath.normpath(posixpath.join(current_parent, unquote(parsed.path)))
            target_path = (site / target_rel).resolve()
            try:
                target_path.relative_to(site.resolve())
            except ValueError:
                return value
            if target_rel in chapter_ids and name == "href":
                target = f"#{chapter_ids[target_rel]}"
                if parsed.fragment:
                    target += f"--{unquote(parsed.fragment)}"
                return target
            if target_path.is_file():
                target = urlsplit(target_path.as_uri())
                return urlunsplit((target.scheme, target.netloc, target.path, parsed.query, parsed.fragment))
            return value

        converted = _pdf_code_spacing(_serialize(body, transform))
        headings = _HeadingParser()
        headings.feed(body)
        document_pages.append((relative, chapter_ids[relative], converted, headings.headings))

    toc = []
    for relative, chapter, _, headings in document_pages:
        toc.append(f'<li><a href="#{chapter}">{html.escape(titles[relative])}</a>')
        if headings:
            toc.append("<ul>")
            toc.extend(
                f'<li class="toc-level-{level}"><a href="#{chapter}--{html.escape(ident, quote=True)}">{html.escape(heading)}</a></li>'
                for level, ident, heading in headings
                if level > 1
            )
            toc.append("</ul>")
        toc.append("</li>")
    cover_page = ""
    if cover:
        cover_page = f'<section class="cover-image"><img src="{html.escape(cover.as_uri(), quote=True)}" alt="Cover for {html.escape(title, quote=True)}"></section>'
    content = "".join(
        f'<section class="chapter" id="{chapter}">{body}</section>' for _, chapter, body, _ in document_pages
    )
    modified = html.escape(built_at, quote=True)
    source_version_escaped = html.escape(source_version, quote=True)
    title_escaped = html.escape(title)
    author_escaped = html.escape(author)
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title_escaped}</title>
<meta name="author" content="{html.escape(author, quote=True)}">
<meta name="generator" content="Doc Forge {_project_version()}">
<meta name="dcterms.modified" content="{modified}">
<meta name="docforge:source-version" content="{source_version_escaped}">
<meta name="description" content="{title_escaped}, source version {source_version_escaped}">
</head><body>
{cover_page}<section class="title-page"><h1>{title_escaped}</h1><p class="author">{author_escaped}</p>
<p>Source version {source_version_escaped}</p><p>Built with Doc Forge {_project_version()} on {modified}</p></section>
<nav class="toc"><h1>Contents</h1><ol>{''.join(toc)}</ol></nav>
{content}</body></html>'''


def _pdf_css(page_size: str) -> str:
    pygments = HtmlFormatter(cssclass="codehilite").get_style_defs(".codehilite")
    return f'''@page {{ size: {page_size}; margin: 17mm 18mm 19mm; @bottom-right {{ content: counter(page); color: #64748b; font-size: 9pt; }} }}
body {{ color: #202b3c; font: 10pt/1.5 serif; }}
h1, h2, h3, h4 {{ color: #172a46; line-height: 1.2; break-after: avoid; }}
h1 {{ font-size: 25pt; }} h2 {{ font-size: 17pt; margin-top: 1.5em; }} h3 {{ font-size: 13pt; }}
a {{ color: #244d9e; text-decoration: none; }}
.title-page {{ break-after: page; min-height: 230mm; display: flex; flex-direction: column; justify-content: center; }}
.title-page h1 {{ font-size: 36pt; }} .author {{ font-size: 16pt; }}
.cover-image {{ break-after: page; height: 245mm; display: flex; align-items: center; justify-content: center; }}
.cover-image img {{ max-width: 100%; max-height: 100%; object-fit: contain; }}
.toc {{ break-after: page; }} .toc ol {{ padding-left: 1.5em; }} .toc li {{ margin: 0.25em 0; }}
.toc a::after {{ content: leader('.') target-counter(attr(href), page); }}
.toc-level-3 {{ margin-left: 1em; font-size: 9pt; }} .toc-level-4, .toc-level-5, .toc-level-6 {{ margin-left: 2em; font-size: 8pt; }}
.heading-anchor {{ display: none; }}
.chapter {{ break-before: page; }}
p, li, blockquote {{ orphans: 3; widows: 3; }}
pre {{ white-space: pre-wrap; overflow-wrap: anywhere; background: #f2f4f8; padding: 0.8em; border-radius: 4px; font-size: 8pt; break-inside: avoid; }}
code {{ font-family: monospace; }} img {{ max-width: 100%; height: auto; }}
table {{ border-collapse: collapse; width: 100%; font-size: 9pt; }} th, td {{ border: 1px solid #cbd5e1; padding: 5px 7px; text-align: left; }}
blockquote {{ border-left: 3px solid #8ba4d4; margin-left: 0; padding-left: 1em; color: #475569; }}
{pygments}'''


def _write_pdf(markup: str, output: Path, page_size: str) -> None:
    try:
        from weasyprint import CSS, HTML
    except ImportError as error:
        raise ValueError("导出 PDF 需要 WeasyPrint，请运行 `uv sync` 安装项目依赖。") from error
    HTML(string=markup).write_pdf(target=str(output), stylesheets=[CSS(string=_pdf_css(page_size))])


def _xhtml_for_page(
    body: str,
    relative: str,
    title: str,
    author: str,
    built_at: str,
    source_version: str,
    package_version: str,
    language: str = "en",
) -> str:
    language = _epub_language(language)
    xml_language = html.escape(language, quote=True)

    def transform(_tag: str, name: str, value: str) -> str:
        if name not in {"href", "src"}:
            return value
        parsed = urlsplit(value)
        if parsed.scheme or parsed.netloc:
            return value
        path = unquote(parsed.path)
        if name == "href" and path.lower().endswith(".html"):
            path = path[:-5] + ".xhtml"
        fragment = quote(unquote(parsed.fragment), safe="!$&'()*+,;=:@/?-._~")
        return urlunsplit(("", "", _epub_href(path), parsed.query, fragment))

    parser = _EpubSerializer(transform, language)
    parser.feed(body)
    parser.close()
    content = "".join(parser.parts)
    styles_path = posixpath.relpath("docforge.css", start=posixpath.dirname(relative) or ".")
    if language.casefold().split("-")[0] == "zh":
        metadata = (
            f"由 Doc Forge {html.escape(package_version)} 于 {html.escape(built_at)} 构建，"
            f"源版本 {html.escape(source_version)}。"
        )
    else:
        metadata = (
            f"Built with Doc Forge {html.escape(package_version)} on "
            f"{html.escape(built_at)}. Source version {html.escape(source_version)}."
        )
    return f'''<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{xml_language}" lang="{xml_language}">
<head><meta charset="utf-8" /><title>{html.escape(title)}</title>
<meta name="author" content="{html.escape(author, quote=True)}" /><meta name="generator" content="Doc Forge {html.escape(package_version, quote=True)}" />
<meta name="dcterms.modified" content="{html.escape(built_at, quote=True)}" />
<meta name="docforge:source-version" content="{html.escape(source_version, quote=True)}" />
<link rel="stylesheet" type="text/css" href="{html.escape(styles_path, quote=True)}" /></head>
<body><main>{content}</main><footer class="build-metadata"><p>{metadata}</p></footer></body></html>'''


def _nav_xhtml(
    pages: list[tuple[str, str, str, list[tuple[int, str, str]]]],
    title: str,
    language: str = "en",
) -> str:
    language = _epub_language(language)
    xml_language = html.escape(language, quote=True)
    contents = _epub_labels(language)["contents"]

    def heading_list(nodes: list) -> str:
        if not nodes:
            return ""
        return "<ol>" + "".join(
            f'<li><a href="{html.escape(href, quote=True)}">{html.escape(label)}</a>'
            f'{heading_list(children)}</li>'
            for href, label, children in nodes
        ) + "</ol>"

    entries = []
    for relative, _, page_title, headings in pages:
        page_href = _epub_href(relative)
        entries.append(f'<li><a href="{html.escape(page_href, quote=True)}">{html.escape(page_title)}</a>')
        nested: list = []
        parents = [(0, nested)]
        skip_title = True
        for level, ident, heading in headings:
            if level == 1 and skip_title:
                skip_title = False
                parents = parents[:1]
                continue
            while len(parents) > 1 and level <= parents[-1][0]:
                parents.pop()
            children: list = []
            parents[-1][1].append((f"{page_href}#{_epub_href(ident)}", heading, children))
            parents.append((level, children))
        entries.append(heading_list(nested))
        entries.append("</li>")
    return f'''<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{xml_language}" lang="{xml_language}">
<head><title>{contents}</title><link rel="stylesheet" type="text/css" href="docforge.css" /></head>
<body><nav epub:type="toc" id="toc"><h1>{html.escape(title)} {contents}</h1><ol>{''.join(entries)}</ol></nav></body></html>'''


def _write_epub(
    output: Path,
    site: Path,
    page_files: list[Path],
    source: Path,
    title: str,
    author: str,
    cover: Path | None,
    built_at: str,
    source_version: str,
    package_version: str,
    language: str = "en",
) -> None:
    language = _epub_language(language)
    xml_language = html.escape(language, quote=True)
    labels = _epub_labels(language)
    if cover and cover.suffix.lower() not in {".gif", ".jpeg", ".jpg", ".png", ".svg"}:
        raise ValueError("EPUB 封面必须使用 PNG、JPEG、GIF 或 SVG 格式")

    page_relatives = {path.relative_to(source).with_suffix(".html").as_posix() for path in page_files}
    spine: list[str] = []
    nav_pages: list[tuple[str, str, str, list[tuple[int, str, str]]]] = []
    for index, page_file in enumerate(page_files, start=1):
        html_relative = page_file.relative_to(source).with_suffix(".html").as_posix()
        page_html = site / html_relative
        body = _content(page_html.read_text(encoding="utf-8"))
        title_for_page = _page_title(body, page_file.stem.replace("-", " ").title())
        heading_parser = _HeadingParser()
        heading_parser.feed(body)
        xhtml_relative = html_relative[:-5] + ".xhtml"
        spine_id = f"page-{index}"
        spine.append(f'<itemref idref="{spine_id}" />')
        nav_pages.append((xhtml_relative, spine_id, title_for_page, heading_parser.headings))

    epub_root = output.parent / f".docforge-{output.stem}-epub-work"
    if epub_root.exists():
        shutil.rmtree(epub_root)
    oebps = epub_root / "OEBPS"
    oebps.mkdir(parents=True)
    (epub_root / "META-INF").mkdir()
    (epub_root / "META-INF" / "container.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml" />'
        '</rootfiles></container>',
        encoding="utf-8",
    )

    pygments = HtmlFormatter(cssclass="codehilite").get_style_defs(".codehilite")
    (oebps / "docforge.css").write_text(
        "body{font-family:serif;line-height:1.55;margin:5%}h1,h2,h3,h4{line-height:1.2;color:#172a46}.heading-anchor{display:none}"
        "img{max-width:100%;height:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f2f4f8;padding:.8em}"
        "code{font-family:monospace}table{border-collapse:collapse}th,td{border:1px solid #cbd5e1;padding:.35em .5em}"
        ".build-metadata{margin-top:3em;border-top:1px solid #ccd3dd;padding-top:.8em;color:#64748b;font-size:.85em}"
        ".embed-notice{border-left:3px solid #8ba4d4;padding:.4em .8em;color:#475569;background:#f2f4f8}"
        + pygments,
        encoding="utf-8",
    )

    manifest: list[tuple[str, str, str]] = [("nav", "nav.xhtml", "application/xhtml+xml")]
    for index, page_file in enumerate(page_files, start=1):
        html_relative = page_file.relative_to(source).with_suffix(".html").as_posix()
        xhtml_relative = html_relative[:-5] + ".xhtml"
        page_html = site / html_relative
        body = _content(page_html.read_text(encoding="utf-8"))
        title_for_page = nav_pages[index - 1][2]
        destination = oebps / xhtml_relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            _xhtml_for_page(
                body,
                xhtml_relative,
                title_for_page,
                author,
                built_at,
                source_version,
                package_version,
                language,
            ),
            encoding="utf-8",
        )
        manifest.append((f"page-{index}", xhtml_relative, "application/xhtml+xml"))

    (oebps / "nav.xhtml").write_text(
        _nav_xhtml(nav_pages, title, language), encoding="utf-8"
    )
    manifest.append(("styles", "docforge.css", "text/css"))

    for asset in sorted(site.rglob("*")):
        if not asset.is_file():
            continue
        relative = asset.relative_to(site).as_posix()
        if (
            relative in page_relatives
            or relative == "index.html"
            or relative == "handbook.zip"
            or relative.startswith("_docforge/")
        ):
            continue
        destination = oebps / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(asset, destination)
        media_type = _MEDIA_TYPES.get(asset.suffix.lower(), "application/octet-stream")
        manifest.append((f"asset-{len(manifest)}", relative, media_type))

    if cover:
        cover_relative = f"docforge-cover{cover.suffix.lower()}"
        suffix = 2
        while (oebps / cover_relative).exists():
            cover_relative = f"docforge-cover-{suffix}{cover.suffix.lower()}"
            suffix += 1
        shutil.copy2(cover, oebps / cover_relative)
        cover_type = _MEDIA_TYPES.get(cover.suffix.lower(), "application/octet-stream")
        manifest.append(("cover-image", cover_relative, cover_type))
        cover_page = f'''<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{xml_language}" lang="{xml_language}"><head><title>{html.escape(title)}</title>
<link rel="stylesheet" type="text/css" href="docforge.css" /></head><body><main class="cover-page">
<img src="{html.escape(cover_relative, quote=True)}" alt="{html.escape(labels['cover'], quote=True)} {html.escape(title, quote=True)}" />
<h1>{html.escape(title)}</h1><p>{html.escape(author)}</p></main></body></html>'''
        (oebps / "cover.xhtml").write_text(cover_page, encoding="utf-8")
        manifest.append(("cover-page", "cover.xhtml", "application/xhtml+xml"))
        spine.insert(0, '<itemref idref="cover-page" />')

    identifier = uuid.uuid5(uuid.NAMESPACE_URL, f"{title}\0{source_version}\0{source.resolve()}")
    manifest_items = []
    for ident, href, media_type in manifest:
        properties = {
            "nav": ' properties="nav"',
            "cover-image": ' properties="cover-image"',
        }.get(ident, "")
        manifest_items.append(
            f'<item id="{html.escape(ident, quote=True)}" href="{html.escape(_epub_href(href), quote=True)}" '
            f'media-type="{media_type}"{properties} />'
        )
    manifest_xml = "".join(manifest_items)
    opf = f'''<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="book-id" xml:lang="{xml_language}">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="book-id">urn:uuid:{identifier}</dc:identifier><dc:title>{html.escape(title)}</dc:title>
<dc:creator>{html.escape(author)}</dc:creator><dc:language>{xml_language}</dc:language><dc:source>{html.escape(labels['source'])} {html.escape(source_version)}</dc:source>
<dc:date>{built_at[:10]}</dc:date><meta property="dcterms:modified">{built_at}</meta>
</metadata><manifest>{manifest_xml}</manifest><spine>{''.join(spine)}</spine></package>'''
    (oebps / "content.opf").write_text(opf, encoding="utf-8")

    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w") as epub:
        epub.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for path in sorted(epub_root.rglob("*")):
            if path.is_file():
                epub.write(path, path.relative_to(epub_root).as_posix(), compress_type=zipfile.ZIP_DEFLATED)
    shutil.rmtree(epub_root)


def _stamp_html(
    site: Path, built_at: str, source_version: str, package_version: str, author: str
) -> None:
    for page in site.rglob("*.html"):
        markup = page.read_text(encoding="utf-8")
        metadata = (
            f'<meta name="author" content="{html.escape(author, quote=True)}">'
            f'<meta name="generator" content="Doc Forge {html.escape(package_version, quote=True)}">'
            f'<meta name="dcterms.modified" content="{html.escape(built_at, quote=True)}">'
            f'<meta name="docforge:source-version" content="{html.escape(source_version, quote=True)}">'
        )
        markup = markup.replace("</head>", metadata + "</head>", 1)
        footer = (
            f'<span>Source version {html.escape(source_version)}</span>'
            f'<span>Built with Doc Forge {html.escape(package_version)} on {html.escape(built_at)}</span>'
        )
        markup = markup.replace("</footer>", footer + "</footer>", 1)
        page.write_text(markup, encoding="utf-8")


def publish(
    source: Path,
    output: Path,
    formats: Sequence[str],
    title: str,
    author: str,
    cover: Path | None,
    page_size: str,
    *,
    language: str | None = None,
) -> list[str]:
    """Build requested formats and return warnings and generated output paths.

    EPUB language can be configured in ``doc-forge.toml`` or supplied as a
    fallback; existing callers default to English for compatibility.
    """
    source = Path(source).resolve()
    output = Path(output).resolve()
    selected = list(dict.fromkeys(item.lower() for item in formats))
    if not selected or any(item not in {"html", "pdf", "epub"} for item in selected):
        raise ValueError("导出格式必须是 html、pdf 或 epub")
    if not source.is_dir():
        raise ValueError(f"Markdown 源目录不存在：{source}")
    if source == output or source in output.parents or output in source.parents:
        raise ValueError("输出目录必须与手册源目录分开")
    if not title.strip() or not author.strip():
        raise ValueError("书名和作者不能为空")
    normalized_size = _PAGE_SIZES.get(page_size.strip().casefold())
    if not normalized_size:
        raise ValueError(f"不支持的纸张尺寸 {page_size!r}，请选择 A3、A4、A5、Letter、Legal 或 Tabloid")
    cover_path = Path(cover).resolve() if cover else None
    if cover_path and not cover_path.is_file():
        raise ValueError(f"封面图片不存在：{cover_path}")

    output.mkdir(parents=True, exist_ok=True)
    nav_order, configured_version, configured_language = _load_publication_config(source)
    selected_epub_language = configured_language or language or "en"
    source_version = configured_version or _project_version()
    package_version = _project_version()
    built_at = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    page_files = _ordered_markdown(source, nav_order)
    if not page_files:
        raise ValueError(f"源目录中没有 Markdown 文档：{source}")

    slug = re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-") or "handbook"
    warnings: list[str] = []
    staged_outputs: list[tuple[Path, Path, str]] = []
    with TemporaryDirectory(prefix=".docforge-publish-", dir=output) as temporary:
        work = Path(temporary)
        stage = work / "site"
        locale = "zh" if _epub_language(selected_epub_language).casefold().startswith("zh") else "en"
        warnings.extend(build_site(source, stage, title, nav_order, locale=locale))
        _stamp_html(stage, built_at, source_version, package_version, author)

        titles: dict[str, str] = {}
        for path in page_files:
            relative = path.relative_to(source).with_suffix(".html").as_posix()
            body = _content((stage / relative).read_text(encoding="utf-8"))
            titles[relative] = _page_title(body, path.stem.replace("-", " ").title())

        if "html" in selected:
            staged_html = work / "html"
            shutil.copytree(stage, staged_html)
            html_output = output / "html"
            staged_outputs.append(
                (staged_html, html_output, f"Built searchable HTML handbook in {html_output}")
            )
        if "pdf" in selected:
            staged_pdf = work / f"{slug}.pdf"
            pdf_warnings: list[str] = []
            _write_pdf(
                _pdf_markup(
                    stage,
                    page_files,
                    source,
                    titles,
                    built_at,
                    source_version,
                    title,
                    author,
                    cover_path,
                    pdf_warnings,
                ),
                staged_pdf,
                normalized_size,
            )
            warnings.extend(pdf_warnings)
            pdf_output = output / f"{slug}.pdf"
            staged_outputs.append(
                (staged_pdf, pdf_output, f"Built print-ready PDF in {pdf_output}")
            )
        if "epub" in selected:
            staged_epub = work / f"{slug}.epub"
            _write_epub(
                staged_epub,
                stage,
                page_files,
                source,
                title,
                author,
                cover_path,
                built_at,
                source_version,
                package_version,
                selected_epub_language,
            )
            epub_output = output / f"{slug}.epub"
            staged_outputs.append(
                (staged_epub, epub_output, f"Built portable EPUB in {epub_output}")
            )

        backups: list[tuple[Path, Path]] = []
        installed: list[Path] = []
        try:
            for index, (staged, destination, _) in enumerate(staged_outputs):
                if destination.exists() or destination.is_symlink():
                    backup = work / f"backup-{index}"
                    destination.replace(backup)
                    backups.append((backup, destination))
                staged.replace(destination)
                installed.append(destination)
        except BaseException:
            for destination in reversed(installed):
                if destination.is_dir():
                    shutil.rmtree(destination)
                else:
                    destination.unlink(missing_ok=True)
            for backup, destination in reversed(backups):
                backup.replace(destination)
            raise

    return warnings + [message for _, _, message in staged_outputs]
