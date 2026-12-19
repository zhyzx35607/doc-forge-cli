"""将一篇或多篇 Markdown 导出为自包含的离线 HTML。"""

from __future__ import annotations

import base64
import html
import mimetypes
import tempfile
from collections.abc import Sequence
from os import PathLike
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from markdown_it.token import Token
from pygments.formatters import HtmlFormatter

from doc_forge.heading_index import _heading_text, _slug, _unique_slug
from doc_forge.render import MARKDOWN_SUFFIXES, _make_markdown, resolve_local_image

_STYLES = """
body {
  max-width: 56rem; margin: 0 auto; padding: 2rem 1.5rem;
  color: #243044; background: #fff; line-height: 1.75;
  font-family: system-ui, "Noto Sans CJK SC", "Microsoft YaHei", sans-serif;
  overflow-wrap: anywhere;
}
h1, h2, h3, h4, h5, h6 { line-height: 1.4; scroll-margin-top: 1rem; }
h1, h2 { padding-bottom: .3em; border-bottom: 1px solid #dce2eb; }
a { color: #1556a3; text-underline-offset: .15em; }
.heading-anchor { margin-left: .5em; font-size: .8em; text-decoration: none; }
.external-note { font-size: .88em; color: #596579; }
img { max-width: 100%; height: auto; }
pre { overflow-x: auto; padding: 1rem; border-radius: .4rem; background: #f4f6f9; }
code { font-family: ui-monospace, "Cascadia Code", Consolas, monospace; }
:not(pre) > code { padding: .1em .3em; border-radius: .2em; background: #f0f3f7; }
blockquote { margin-left: 0; padding-left: 1rem; border-left: .25rem solid #bdc9db; }
table { display: block; max-width: 100%; overflow-x: auto; border-collapse: collapse; }
th, td { padding: .5rem .8rem; border: 1px solid #cbd4e1; text-align: left; }
th { background: #f0f3f7; }
hr { border: 0; border-top: 1px solid #dce2eb; margin: 2rem 0; }
.manual-header { margin-bottom: 2rem; padding-bottom: 1rem; border-bottom: 2px solid #bdc9db; }
.manual-header h1 { margin-bottom: .5rem; border: 0; }
.manual-actions { color: #596579; font-size: .9rem; }
@media print {
  body { max-width: none; padding: 0; color: #000; }
  .heading-anchor, .manual-actions { display: none !important; }
  h1, h2, h3, h4, h5, h6 { break-after: avoid; }
  p, li { orphans: 2; widows: 2; }
  pre {
    max-width: 100%; overflow: visible; white-space: pre-wrap;
    overflow-wrap: anywhere; word-break: break-word; break-inside: auto;
    orphans: 2; widows: 2;
  }
  pre code, pre code span {
    white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word;
  }
  table { display: table; width: 100%; table-layout: fixed; overflow: visible; }
  thead { display: table-header-group; }
  tfoot { display: table-footer-group; }
  tr { break-inside: avoid; }
  th, td { overflow-wrap: anywhere; word-break: break-word; }
  img { max-width: 100%; max-height: 230mm; object-fit: contain; break-inside: avoid; }
}
"""


def _set_headings(tokens: list[Token]) -> str:
    used_slugs: set[str] = set()
    title = ""
    for index, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        inline = tokens[index + 1] if index + 1 < len(tokens) else None
        label = _heading_text(inline.children or []) if inline and inline.type == "inline" else ""
        ident = _unique_slug(_slug(label) or "section", used_slugs)
        token.meta["slug"] = ident
        if index + 2 < len(tokens) and tokens[index + 2].type == "heading_close":
            tokens[index + 2].meta["slug"] = ident
        if token.tag == "h1" and not title:
            title = label
    return title


def _chapter_heading(label: str) -> list[Token]:
    opening = Token("heading_open", "h1", 1)
    opening.block = True
    inline = Token("inline", "", 0)
    inline.content = label
    text = Token("text", "", 0)
    text.content = label
    inline.children = [text]
    closing = Token("heading_close", "h1", -1)
    closing.block = True
    return [opening, inline, closing]


def _prepare_resources(tokens: list[Token], source: Path) -> None:
    links: list[bool] = []
    for token in tokens:
        if token.children:
            _prepare_resources(token.children, source)
        if token.type == "link_open":
            parsed = urlsplit(token.attrGet("href") or "")
            external = bool(parsed.scheme or parsed.netloc)
            links.append(external)
            if external:
                token.attrSet("rel", "noopener noreferrer")
                token.attrJoin("class", "external-link")
        elif token.type == "link_close" and links:
            token.meta["external"] = links.pop()
        elif token.type == "image":
            href = token.attrGet("src") or ""
            parsed = urlsplit(href)
            if parsed.scheme.lower() == "data":
                continue
            if parsed.scheme.lower() not in {"", "file"} or parsed.netloc not in {"", "localhost"}:
                label = _heading_text(token.children or []) or token.content or "图片"
                network_image = parsed.scheme.lower() in {"http", "https"}
                note = "（外部图片，需联网查看）" if network_image else "（外部图片，不支持此协议）"
                token.type = "html_inline"
                token.tag = ""
                token.attrs = {}
                token.children = None
                label = f'{html.escape(label)}<span class="external-note">{note}</span>'
                token.content = (
                    f'<span class="external-image">{label}</span>' if links or not network_image else
                    f'<a class="external-image" href="{html.escape(href, quote=True)}" '
                    f'rel="noopener noreferrer">{label}</a>'
                )
                continue
            if not parsed.path:
                raise ValueError(f"Markdown 图片缺少本地路径：{href}")
            image_path = resolve_local_image(source.parent, href)
            try:
                encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
            except OSError as error:
                raise ValueError(f"无法读取本地图片：{image_path}") from error
            media_type = mimetypes.guess_type(image_path.name)[0] or "application/octet-stream"
            token.attrSet("src", f"data:{media_type};base64,{encoded}")


def _table_of_contents(tokens: list[Token]) -> str:
    entries = []
    for index, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        inline = tokens[index + 1] if index + 1 < len(tokens) else None
        label = _heading_text(inline.children or []) if inline and inline.type == "inline" else ""
        entries.append((int(token.tag[1:]), token.meta["slug"], label))
    if not entries:
        return ""

    parts = ['<nav aria-label="文档目录"><h2>目录</h2><ul>']
    levels: list[int] = []
    for level, ident, label in entries:
        if levels and level > levels[-1]:
            parts.append("<ul>")
        else:
            while levels and level <= levels[-1]:
                parts.append("</li>")
                levels.pop()
                if levels and level <= levels[-1]:
                    parts.append("</ul>")
        parts.append(f'<li><a href="#{quote(ident)}">{html.escape(label)}</a>')
        levels.append(level)
    while levels:
        parts.append("</li>")
        levels.pop()
        if levels:
            parts.append("</ul>")
    parts.append("</ul></nav>\n")
    return "".join(parts)


def _rewrite_document_links(
    tokens: list[Token],
    source: Path,
    targets: dict[Path, tuple[str, dict[str, str]]],
) -> None:
    for token in tokens:
        if token.children:
            _rewrite_document_links(token.children, source, targets)
        if token.type != "link_open":
            continue
        parsed = urlsplit(token.attrGet("href") or "")
        if parsed.scheme or parsed.netloc:
            continue
        target = (source.parent / unquote(parsed.path)).resolve() if parsed.path else source
        if target not in targets:
            continue
        document_anchor, headings = targets[target]
        anchor = headings.get(unquote(parsed.fragment)) if parsed.fragment else document_anchor
        if anchor is not None:
            token.attrSet("href", f"#{quote(anchor)}")


def _document(title: str, body: str, navigation: str = "", manual: bool = False) -> str:
    styles = _STYLES + HtmlFormatter(cssclass="codehilite").get_style_defs(".codehilite")
    header = ""
    if manual:
        header = (
            f'<header class="manual-header"><h1>{html.escape(title)}</h1>'
            '<p class="manual-actions">可离线阅读；按 Ctrl+P（macOS：Command+P）'
            '打开浏览器打印预览，可打印或另存为 PDF。</p></header>\n'
        )
    policy = (
        "default-src 'none'; img-src data:; style-src 'unsafe-inline'; "
        "script-src 'none'; connect-src 'none'; font-src 'none'; "
        "object-src 'none'; frame-src 'none'; media-src 'none'; "
        "base-uri 'none'; form-action 'none'"
    )
    return (
        '<!doctype html>\n<html lang="zh-CN">\n<head>\n'
        '<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<meta name="referrer" content="no-referrer">\n'
        f'<title>{html.escape(title)}</title>\n<style>{styles}</style>\n'
        f'</head>\n<body>\n<main>{header}{navigation}<article>\n{body}</article></main>\n</body>\n</html>\n'
    )


def export_html(
    source: Path | Sequence[Path], output: Path, toc: bool = False,
    title: str | None = None, manual: bool = False,
) -> Path:
    """按输入顺序导出 Markdown；manual 添加手册页首及缺少的篇章标题。"""
    if title is not None:
        if not isinstance(title, str) or not title.strip():
            raise ValueError("HTML 标题必须是非空字符串")
        title = title.strip()
    sources = [source] if isinstance(source, (str, PathLike)) else list(source)
    if not sources:
        raise ValueError("HTML 输入至少需要一个 Markdown 文件")
    sources = [Path(path).expanduser().resolve() for path in sources]
    output = Path(output).expanduser().resolve()
    for path in sources:
        if path.is_dir():
            raise ValueError(f"HTML 输入必须是 Markdown 文件：{path}")
        if not path.is_file():
            raise ValueError(f"Markdown 源文件不存在：{path}")
        if path == output or (output.exists() and path.samefile(output)):
            raise ValueError("HTML 输出文件不能覆盖 Markdown 源文件")
        if path.suffix.lower() not in MARKDOWN_SUFFIXES:
            raise ValueError("HTML 源文件必须是 Markdown 文件")
    if output.suffix.lower() not in {".html", ".htm"}:
        raise ValueError("HTML 输出文件名必须以 .html 或 .htm 结尾")

    renderer = _make_markdown(locale="zh")
    renderer.options["html"] = False

    def link_close(tokens, index, _options, _env):
        note = '<span class="external-note">（外部链接）</span>' if tokens[index].meta.get("external") else ""
        return note + "</a>"

    renderer.renderer.rules["link_close"] = link_close
    documents: list[tuple[Path, list[Token]]] = []
    for path in sources:
        try:
            markdown = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            raise ValueError(f"无法读取 UTF-8 Markdown 源文件：{path}") from error
        if not markdown.strip():
            raise ValueError(f"Markdown 源文件内容不能为空：{path}")
        tokens = renderer.parse(markdown)
        chapter_title = _set_headings(tokens)
        if len(sources) > 1 or manual:
            for token in tokens:
                if token.type == "heading_open":
                    token.meta["local_slug"] = token.meta["slug"]
        if manual and not chapter_title:
            label = path.stem.replace("_", " ").replace("-", " ").strip() or "未命名篇章"
            tokens[:0] = _chapter_heading(label)
            _set_headings(tokens)
        documents.append((path, tokens))

    tokens = [token for _, document_tokens in documents for token in document_tokens]
    default_title = _set_headings(tokens) or sources[0].stem.replace("_", " ").replace("-", " ")
    title = title if title is not None else default_title
    navigation = _table_of_contents(tokens) if toc else ""
    document_targets: list[tuple[str, dict[str, str]]] = []
    targets: dict[Path, tuple[str, dict[str, str]]] = {}
    if len(documents) > 1 or manual:
        used_anchors = {token.meta["slug"] for token in tokens if token.type == "heading_open"}
        for index, (path, document_tokens) in enumerate(documents, start=1):
            anchor = _unique_slug(f"document-{index}", used_anchors)
            headings = {
                token.meta["local_slug"]: token.meta["slug"]
                for token in document_tokens
                if token.type == "heading_open" and "local_slug" in token.meta
            }
            document_targets.append((anchor, headings))
            targets.setdefault(path, (anchor, headings))

    bodies: list[str] = []
    for index, (path, document_tokens) in enumerate(documents):
        if document_targets:
            local_targets = dict(targets)
            local_targets[path] = document_targets[index]
            _rewrite_document_links(document_tokens, path, local_targets)
        _prepare_resources(document_tokens, path)
        body = renderer.renderer.render(document_tokens, renderer.options, {})
        if document_targets:
            anchor = document_targets[index][0]
            body = f'<section id="{html.escape(anchor, quote=True)}">\n{body}</section>\n'
        bodies.append(body)
    markup = _document(title, "".join(bodies), navigation, manual)
    temporary: Path | None = None
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", prefix="doc-forge-html-", suffix=".html", delete=False,
            dir=output.parent,
        ) as stream:
            temporary = Path(stream.name)
            stream.write(markup)
        temporary.replace(output)
    except OSError as error:
        raise ValueError(f"无法写入 HTML 输出文件：{output}") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return output
