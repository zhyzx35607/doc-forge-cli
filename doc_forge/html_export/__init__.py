"""将一篇或多篇 Markdown 导出为自包含的离线 HTML。"""

from __future__ import annotations

import base64
import hashlib
import html
import mimetypes
import re
import secrets
import shutil
import tempfile
import unicodedata
import warnings
from collections.abc import Sequence
from os import PathLike
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from markdown_it.rules_inline import image as _parse_image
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
  .manual-chapter + .manual-chapter { break-before: page; }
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

_CODE_COPY_STYLES = """
pre.codehilite { position: relative; padding-top: 2.8rem; }
.copy-code {
  position: absolute; top: .5rem; right: .5rem;
  padding: .2rem .65rem; border: 1px solid #aeb8c5; border-radius: .3rem;
  color: #243044; background: #fff; font: inherit; font-size: .8rem; cursor: pointer;
}
.copy-code:hover { background: #edf1f6; }
.copy-code:focus-visible { outline: 2px solid #1556a3; outline-offset: 2px; }
.copy-code-status {
  position: absolute; top: .65rem; left: 1rem; max-width: calc(100% - 7rem);
  color: #1556a3; font-size: .8rem;
}
.copy-code-selection-marker {
  position: absolute; width: 0; height: 0; overflow: hidden;
}
@media print { .copy-code, .copy-code-status { display: none !important; } }
"""

_CODE_COPY_SCRIPT = r'''(function () {
  "use strict";
  document.querySelectorAll("pre.codehilite").forEach(function (pre) {
    var code = pre.querySelector("code");
    if (!code) return;

    var button = document.createElement("button");
    button.type = "button";
    button.className = "copy-code";
    button.textContent = "复制";
    button.setAttribute("aria-label", "复制代码");

    var status = document.createElement("span");
    status.className = "copy-code-status";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    var selectionMarker = null;

    button.addEventListener("click", async function () {
      try {
        var clipboard = navigator.clipboard;
        if (!clipboard || typeof clipboard.writeText !== "function") {
          throw new Error("剪贴板不可用");
        }
        await clipboard.writeText(code.textContent);
        status.textContent = "已复制";
      } catch (_error) {
        var selection = window.getSelection();
        if (selection) {
          if (!selectionMarker && code.textContent.endsWith("\n")) {
            selectionMarker = document.createElement("span");
            selectionMarker.className = "copy-code-selection-marker";
            selectionMarker.setAttribute("aria-hidden", "true");
            selectionMarker.textContent = "\n";
            pre.insertBefore(selectionMarker, status);
          }
          var range = document.createRange();
          range.setStart(code, 0);
          range.setEndAfter(selectionMarker || code);
          selection.removeAllRanges();
          selection.addRange(range);
        }
        status.textContent = "代码已选中，请手动复制";
      }
    });

    pre.appendChild(status);
    pre.appendChild(button);
  });
})();'''


def _portable_page_stem(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value).strip()
    stem = "".join(
        "-" if character in '<>:"/\\|?*' or unicodedata.category(character) == "Cc" else character
        for character in normalized
    )
    stem = re.sub(r"-+", "-", stem).strip(" .-")
    if not stem:
        stem = "document"
    stem = stem[:70].encode("utf-8")[:210].decode("utf-8", errors="ignore").rstrip(" .-")
    if not stem:
        stem = "document"
    if stem.split(".", 1)[0].upper() in {
        "CON", "PRN", "AUX", "NUL", *(f"COM{index}" for index in range(1, 10)),
        *(f"LPT{index}" for index in range(1, 10)),
    }:
        stem = f"_{stem}"
    return stem


def _page_name_key(value: str) -> str:
    return unicodedata.normalize("NFC", value.casefold())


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


def _prepare_resources(
    tokens: list[Token], source: Path, bundle_images: dict[str, bytes] | None = None,
    line: int | None = None,
) -> None:
    links: list[bool] = []
    for token in tokens:
        token_line = token.map[0] + 1 if token.map else line
        if token_line is not None:
            token_line += token.meta.get("source_line_offset", 0)
        if token.children and token.type != "image":
            _prepare_resources(token.children, source, bundle_images, token_line)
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
                if bundle_images is not None:
                    raise ValueError(
                        f"{source}:{token_line or '?'}: 无法解析 Markdown 图片引用 {href!r}：缺少本地路径"
                    )
                raise ValueError(f"Markdown 图片缺少本地路径：{href}")
            try:
                image_path = resolve_local_image(source.parent, href)
            except ValueError as error:
                if bundle_images is not None:
                    raise ValueError(
                        f"{source}:{token_line or '?'}: 无法解析 Markdown 图片引用 {href!r}：{error}"
                    ) from error
                raise
            try:
                image_bytes = image_path.read_bytes()
            except OSError as error:
                if bundle_images is not None:
                    raise ValueError(
                        f"{source}:{token_line or '?'}: 无法读取 Markdown 图片引用 {href!r}：{image_path}"
                    ) from error
                raise ValueError(f"无法读取本地图片：{image_path}") from error
            if bundle_images is not None:
                suffix = image_path.suffix.lower()
                if not suffix:
                    media_type = mimetypes.guess_type(image_path.name)[0]
                    suffix = mimetypes.guess_extension(media_type or "") or ".bin"
                identity = image_path.as_posix().encode("utf-8") + b"\0" + image_bytes
                image_name = f"{hashlib.sha256(identity).hexdigest()}{suffix}"
                bundle_images[image_name] = image_bytes
                token.attrSet("src", f"_images/{quote(image_name, safe='._-')}")
            else:
                media_type = mimetypes.guess_type(image_path.name)[0] or "application/octet-stream"
                encoded = base64.b64encode(image_bytes).decode("ascii")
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


def _rewrite_bundle_links(
    tokens: list[Token],
    source: Path,
    targets: dict[Path, str],
    omitted_targets: set[Path],
) -> None:
    for token in tokens:
        if token.children:
            _rewrite_bundle_links(token.children, source, targets, omitted_targets)
        if token.type != "link_open":
            continue
        href = token.attrGet("href") or ""
        parsed = urlsplit(href)
        if parsed.scheme or parsed.netloc or not parsed.path:
            continue
        target = (source.parent / unquote(parsed.path)).resolve()
        page_name = targets.get(target)
        if page_name is None:
            omitted_targets.add(target)
            continue
        page_href = quote(page_name, safe="._-")
        if parsed.query:
            page_href += f"?{parsed.query}"
        if parsed.fragment:
            page_href += f"#{parsed.fragment}"
        token.attrSet("href", page_href)


def _document(
    title: str, body: str, navigation: str = "", manual: bool = False,
    bundle_images: bool = False, code_copy: bool = False,
) -> str:
    styles = _STYLES + HtmlFormatter(cssclass="codehilite").get_style_defs(".codehilite")
    if code_copy:
        styles += _CODE_COPY_STYLES
    header = ""
    if manual:
        header = (
            f'<header class="manual-header"><h1>{html.escape(title)}</h1>'
            '<p class="manual-actions">可离线阅读；按 Ctrl+P（macOS：Command+P）'
            '打开浏览器打印预览，可打印或另存为 PDF。</p></header>\n'
        )
    image_policy = "data: 'self'" if bundle_images else "data:"
    nonce = base64.b64encode(secrets.token_bytes(18)).decode("ascii") if code_copy else None
    script_policy = f"'nonce-{nonce}'" if nonce is not None else "'none'"
    policy = (
        f"default-src 'none'; img-src {image_policy}; style-src 'unsafe-inline'; "
        f"script-src {script_policy}; connect-src 'none'; font-src 'none'; "
        "object-src 'none'; frame-src 'none'; media-src 'none'; "
        "base-uri 'none'; form-action 'none'"
    )
    script = (
        f'<script nonce="{nonce}">{_CODE_COPY_SCRIPT}</script>\n'
        if nonce is not None else ""
    )
    return (
        '<!doctype html>\n<html lang="zh-CN">\n<head>\n'
        '<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<meta name="referrer" content="no-referrer">\n'
        f'<title>{html.escape(title)}</title>\n<style>{styles}</style>\n'
        f'</head>\n<body>\n<main>{header}{navigation}<article>\n{body}</article></main>\n'
        f'{script}</body>\n</html>\n'
    )


def _render_html_markup(
    sources: list[Path], toc: bool, title: str | None, manual: bool,
    bundle_images: dict[str, bytes] | None = None,
    bundle_pages: dict[Path, str] | None = None,
    omitted_targets: set[Path] | None = None,
    bundle_navigation: str = "",
    code_copy: bool = False,
) -> str:
    renderer = _make_markdown(locale="zh")
    renderer.options["html"] = False

    def image_with_line(state, silent):
        position = state.pos
        parsed = _parse_image(state, silent)
        if parsed and not silent:
            state.tokens[-1].meta["source_line_offset"] = state.src.count("\n", 0, position)
        return parsed

    if bundle_images is not None:
        renderer.inline.ruler.at("image", image_with_line)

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
    navigation = bundle_navigation + (_table_of_contents(tokens) if toc else "")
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
        if bundle_pages is not None:
            _rewrite_bundle_links(
                document_tokens,
                path,
                bundle_pages,
                omitted_targets if omitted_targets is not None else set(),
            )
        elif document_targets:
            local_targets = dict(targets)
            local_targets[path] = document_targets[index]
            _rewrite_document_links(document_tokens, path, local_targets)
        _prepare_resources(document_tokens, path, bundle_images)
        body = renderer.renderer.render(document_tokens, renderer.options, {})
        if document_targets:
            anchor = document_targets[index][0]
            chapter_class = ' class="manual-chapter"' if manual else ""
            body = f'<section id="{html.escape(anchor, quote=True)}"{chapter_class}>\n{body}</section>\n'
        bodies.append(body)
    return _document(
        title, "".join(bodies), navigation, manual, bundle_images is not None, code_copy,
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

    markup = _render_html_markup(sources, toc, title, manual, code_copy=True)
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


def export_html_bundle(
    source: Path | Sequence[Path], output_dir: Path, toc: bool = True,
    title: str | None = None,
) -> Path:
    """将选定 Markdown 导出至新建或空目录，包含分篇页面、整本打印页与本地图片。"""
    if title is not None:
        if not isinstance(title, str) or not title.strip():
            raise ValueError("HTML 标题必须是非空字符串")
        title = title.strip()
    sources = [source] if isinstance(source, (str, PathLike)) else list(source)
    if not sources:
        raise ValueError("HTML 文档包至少需要一个 Markdown 文件")
    sources = [Path(path).expanduser().resolve() for path in sources]
    if len(set(sources)) != len(sources):
        raise ValueError("HTML 文档包不能重复包含同一 Markdown 文件")
    output_dir = Path(output_dir).expanduser().resolve()
    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError(f"HTML 文档包输出路径必须是目录：{output_dir}")
    for path in sources:
        if path.is_dir():
            raise ValueError(f"HTML 输入必须是 Markdown 文件：{path}")
        if not path.is_file():
            raise ValueError(f"Markdown 源文件不存在：{path}")
        if path.suffix.lower() not in MARKDOWN_SUFFIXES:
            raise ValueError("HTML 源文件必须是 Markdown 文件")
        if path.is_relative_to(output_dir):
            raise ValueError("HTML 文档包输出目录不能覆盖 Markdown 源文件或其上级目录")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise ValueError(f"HTML 文档包输出目录必须为空：{output_dir}")

    images: dict[str, bytes] = {}
    omitted_targets: set[Path] = set()
    print_link = '<p class="manual-actions"><a href="print.html">打印整本手册</a></p>\n'
    if len(sources) == 1:
        page_names = {sources[0]: "index.html"}
        pages = [("index.html", _render_html_markup(
            sources, toc, title, False, images, page_names, omitted_targets, print_link,
            code_copy=True,
        ))]
        index_markup = pages[0][1]
    else:
        used_names = {"index.html", "print.html"}
        page_names: dict[Path, str] = {}
        for path in sources:
            stem = _portable_page_stem(path.stem or "document")
            page_name = f"{stem}.html"
            suffix = 2
            while _page_name_key(page_name) in used_names:
                page_name = f"{stem}-{suffix}.html"
                suffix += 1
            used_names.add(_page_name_key(page_name))
            page_names[path] = page_name

        page_links = "".join(
            f'<li><a href="{quote(page_name, safe="._-")}">{html.escape(path.stem)}</a></li>'
            for path, page_name in ((path, page_names[path]) for path in sources)
        )
        navigation = (
            '<nav aria-label="篇章导航"><p><a href="index.html">首页</a></p>'
            f'{print_link}<h2>篇章</h2><ul>{page_links}</ul></nav>\n'
        )
        pages = [
            (page_names[path], _render_html_markup(
                [path], toc, None, False, images, page_names, omitted_targets, navigation,
                code_copy=True,
            ))
            for path in sources
        ]
        landing_title = title or "文档目录"
        landing_body = f'<nav aria-label="文档目录"><h2>文档</h2><ul>{page_links}</ul></nav>\n'
        index_markup = _document(landing_title, landing_body, print_link, bundle_images=True)

    print_markup = _render_html_markup(
        sources, toc, title, True, images,
        bundle_navigation=(
            '<nav class="manual-actions" aria-label="手册操作">'
            '<a href="index.html">返回手册</a></nav>\n'
        ),
    )

    stage: Path | None = None
    try:
        output_dir.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix="doc-forge-html-bundle-", dir=output_dir.parent))
        (stage / "index.html").write_text(index_markup, encoding="utf-8")
        (stage / "print.html").write_text(print_markup, encoding="utf-8")
        for page_name, markup in pages:
            if page_name != "index.html":
                (stage / page_name).write_text(markup, encoding="utf-8")
        image_dir = stage / "_images"
        image_dir.mkdir()
        for image_name, image_bytes in images.items():
            (image_dir / image_name).write_bytes(image_bytes)

        if omitted_targets:
            target_list = "、".join(str(path) for path in sorted(omitted_targets))
            warnings.warn(
                f"HTML 文档包未包含以下本地链接目标（文档或附件）：{target_list}；"
                "仅导出显式输入的 Markdown 和所引用的本地图片，不递归收集链接目标。",
                UserWarning,
                stacklevel=2,
            )

        stage.replace(output_dir)
        stage = None
    except OSError as error:
        raise ValueError(f"无法写入 HTML 文档包：{output_dir}") from error
    finally:
        if stage is not None:
            shutil.rmtree(stage, ignore_errors=True)
    return output_dir / "index.html"
