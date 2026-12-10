"""把 Markdown 讲稿生成为不依赖网络的离线幻灯片。"""

from __future__ import annotations

import hashlib
import html
import re
from importlib.resources import files
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

import yaml
from pygments.formatters import HtmlFormatter

from doc_forge.render import _inline_text, _make_markdown

_NOTES = re.compile(r"<!--\s*notes:\s*(.*?)-->", re.DOTALL | re.IGNORECASE)
_MARKDOWN_SUFFIXES = {".md", ".markdown", ".mdown"}
_FRONT_MATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)^---[ \t]*(?:\r?\n|\Z)", re.DOTALL | re.MULTILINE)
_FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_FENCE_CLOSE = re.compile(r"^ {0,3}(`+|~+)[ \t]*(?:\r?\n)?$")
_PAGE_MARKER = re.compile(r"^ {0,3}---[ \t]*(?:\r?\n)?$")
_PAGE_BREAK = "<!-- doc-forge-page-break -->"
_HTML_IMG = re.compile(r"<!--.*?-->|<img\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*>", re.IGNORECASE | re.DOTALL)
_HTML_ATTRIBUTE = re.compile(r"([^\s=/>]+)(?:\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+)))?")


def _markdown_with_page_markers(text: str) -> str:
    """让独占一行的 `---` 始终分页，同时保留代码围栏和 YAML 前置信息。"""
    front_matter = _FRONT_MATTER.match(text)
    if front_matter:
        try:
            metadata = yaml.safe_load(front_matter.group(1))
        except yaml.YAMLError:
            metadata = False
        if isinstance(metadata, dict):
            text = text[front_matter.end():]
    lines = text.splitlines(keepends=True)
    normalized: list[str] = []
    fence_char: str | None = None
    fence_size = 0
    in_html_comment = False
    for index, line in enumerate(lines):
        opening = _FENCE_OPEN.match(line)
        if fence_char is not None:
            closing = _FENCE_CLOSE.fullmatch(line)
            if closing and closing.group(1)[0] == fence_char and len(closing.group(1)) >= fence_size:
                fence_char = None
                fence_size = 0
            normalized.append(line)
            continue
        if in_html_comment:
            normalized.append(line)
            in_html_comment = _html_comment_open(line, in_html_comment)
            continue
        if opening:
            fence_char = opening.group(1)[0]
            fence_size = len(opening.group(1))
            normalized.append(line)
            continue
        if _PAGE_MARKER.fullmatch(line) and not in_html_comment:
            if normalized and normalized[-1].strip():
                normalized.append("\n")
            normalized.append(f"{_PAGE_BREAK}\n")
            if index + 1 < len(lines) and lines[index + 1].strip():
                normalized.append("\n")
        else:
            normalized.append(line)
        in_html_comment = _html_comment_open(line, in_html_comment)
    return "".join(normalized)


def _html_comment_open(line: str, in_comment: bool) -> bool:
    """Track multiline HTML comments without treating their contents as Markdown syntax."""
    position = 0
    while True:
        marker = "-->" if in_comment else "<!--"
        found = line.find(marker, position)
        if found < 0:
            return in_comment
        in_comment = not in_comment
        position = found + len(marker)


def _pages(tokens: list) -> list[tuple[list, str]]:
    pages: list[tuple[list, str]] = []
    body = []
    notes: list[str] = []
    for token in tokens:
        if token.type == "html_block" and token.content.strip() == _PAGE_BREAK:
            if body:
                pages.append((body, "\n\n".join(notes)))
            body, notes = [], []
            continue
        if token.type == "html_block":
            notes.extend(match.group(1).strip() for match in _NOTES.finditer(token.content))
            token.content = _NOTES.sub("", token.content)
            if not token.content.strip():
                continue
        elif token.children:
            notes.extend(_extract_inline_notes(token.children))
        body.append(token)
    if body:
        pages.append((body, "\n\n".join(notes)))
    return pages


def _extract_inline_notes(tokens: list) -> list[str]:
    """Move notes written inside headings or paragraphs out of audience content."""
    notes: list[str] = []
    for token in tokens:
        if token.children:
            notes.extend(_extract_inline_notes(token.children))
        if token.type == "html_inline":
            notes.extend(match.group(1).strip() for match in _NOTES.finditer(token.content))
            token.content = _NOTES.sub("", token.content)
    return notes


def _local_image_url(href: str, source: Path, assets: dict[str, bytes]) -> str:
    parsed = urlsplit(href)
    if parsed.scheme == "data":
        return href
    if parsed.scheme or parsed.netloc:
        raise ValueError(f"离线幻灯片需要本地图片，请先下载并使用相对路径：{href}")
    # 图片路径遵循本地 Markdown 的用法，允许复用 ../assets 等共享素材。
    image = (source.parent / unquote(parsed.path)).resolve()
    if not parsed.path or not image.is_file():
        raise ValueError(f"找不到幻灯片图片：{href}")
    content = image.read_bytes()
    name = hashlib.sha256(content).hexdigest()[:20] + image.suffix.lower()
    assets[name] = content
    return urlunsplit(("", "", quote(f"assets/{name}"), "", parsed.fragment))


def _images(tokens: list, source: Path, assets: dict[str, bytes]) -> None:
    for token in tokens:
        if token.children:
            _images(token.children, source, assets)
        if token.type in {"html_block", "html_inline"} and "<img" in token.content.lower():
            token.content = _package_html_images(token.content, source, assets)
        if token.type != "image":
            continue
        href = token.attrGet("src") or ""
        token.attrSet("src", _local_image_url(href, source, assets))


def _package_html_images(content: str, source: Path, assets: dict[str, bytes]) -> str:
    def replace_image(match: re.Match[str]) -> str:
        tag = match.group()
        if tag.startswith("<!--"):
            return tag
        attributes = list(_HTML_ATTRIBUTE.finditer(tag, 4))
        if any(attribute.group(1).lower() == "srcset" for attribute in attributes):
            raise ValueError("HTML 图片的 srcset 请改用 Markdown 图片语法，以便打包为离线资源")
        src = next((attribute for attribute in attributes if attribute.group(1).lower() == "src"), None)
        if not src:
            return tag
        href = next((value for value in src.groups()[1:] if value is not None), "")
        packaged = html.escape(_local_image_url(html.unescape(href), source, assets), quote=True)
        return tag[:src.start()] + f'src="{packaged}"' + tag[src.end():]

    return _HTML_IMG.sub(replace_image, content)


def _page_title(tokens: list, number: int) -> str:
    for index, token in enumerate(tokens[:-1]):
        if token.type == "heading_open" and tokens[index + 1].type == "inline":
            return _inline_text(tokens[index + 1]).strip() or f"第 {number} 页"
    return f"第 {number} 页"


def build_slides(source: Path, output: Path, title: str | None = None) -> int:
    """生成离线演示目录，返回幻灯片页数。"""
    source, output = Path(source).resolve(), Path(output).resolve()
    if not source.is_file() or source.suffix.lower() not in _MARKDOWN_SUFFIXES:
        raise ValueError(f"讲稿必须是存在的 Markdown 文件：{source}")
    if output.exists() and not output.is_dir():
        raise ValueError(f"幻灯片输出位置必须是目录：{output}")
    if output == source or source in output.parents or output in source.parents:
        raise ValueError("导出目录必须位于讲稿文件及其父目录之外")
    if title is not None and not title.strip():
        raise ValueError("幻灯片标题不能为空")

    md = _make_markdown()
    md.renderer.rules["heading_open"] = lambda tokens, idx, *_: f"<{tokens[idx].tag}>"
    md.renderer.rules["heading_close"] = lambda tokens, idx, *_: f"</{tokens[idx].tag}>\n"
    markdown = source.read_text(encoding="utf-8-sig")
    pages = _pages(md.parse(_markdown_with_page_markers(markdown)))
    if not pages:
        raise ValueError("讲稿没有可生成的幻灯片，请添加标题或正文")

    assets: dict[str, bytes] = {}
    sections: list[str] = []
    contents: list[str] = []
    deck_title = title.strip() if title is not None else None
    for number, (tokens, note) in enumerate(pages, start=1):
        page_title = _page_title(tokens, number)
        if number == 1 and deck_title is None:
            deck_title = page_title
        note_tokens = md.parse(note)
        _images(tokens, source, assets)
        _images(note_tokens, source, assets)
        body_html = md.renderer.render(tokens, md.options, {})
        notes_html = md.renderer.render(note_tokens, md.options, {}) or "<p>本页没有讲者备注。</p>"
        hidden = " hidden" if number != 1 else ""
        sections.append(
            f'<section class="slide" id="slide-{number}" '
            f'data-title="{html.escape(page_title, quote=True)}" aria-label="第 {number} 页"{hidden}>'
            f'<div class="slide-content">{body_html}</div>'
            f'<aside class="speaker-notes" aria-label="讲者备注" hidden>{notes_html}</aside>'
            "</section>"
        )
        current = ' aria-current="page"' if number == 1 else ""
        contents.append(f'<li><a href="#slide-{number}"{current}>{number}. {html.escape(page_title)}</a></li>')

    assert deck_title is not None
    safe_title = html.escape(deck_title)
    document = f'''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="default-src 'self' data:; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'none'; frame-src 'none'; object-src 'none'; form-action 'none'; base-uri 'none'">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{safe_title}</title>
  <link rel="stylesheet" href="_docforge/slides.css">
  <link rel="stylesheet" href="_docforge/code.css">
  <script src="_docforge/slides.js" defer></script>
</head>
<body class="deck-layout" data-theme="light">
  <header class="deck-header"><span>Doc Forge · 离线演示</span><h1 class="deck-title">{safe_title}</h1></header>
  <main id="slides" tabindex="-1" aria-label="幻灯片">{"".join(sections)}</main>
  <nav class="deck-controls" aria-label="演示控制">
    <button id="prev-slide" type="button" disabled>上一页</button>
    <label class="page-jump">第 <input id="slide-jump" type="number" min="1" max="{len(pages)}" value="1" step="1" inputmode="numeric" aria-label="跳转到第几页"> 页</label>
    <output id="slide-counter" aria-live="polite" aria-atomic="true">1 / {len(pages)}</output>
    <button id="next-slide" type="button">下一页</button>
    <button id="toc-toggle" type="button" aria-controls="slide-toc" aria-expanded="false">目录</button>
    <button id="notes-toggle" type="button" aria-pressed="false">讲者备注</button>
    <button id="theme-toggle" type="button" aria-pressed="false">深色主题</button>
    <button id="print-slides" type="button">打印 / PDF</button>
  </nav>
  <p class="keyboard-help">← → / 空格 翻页 · Home / End 首尾页 · 输入页码跳转 · T 目录 · N 讲者备注 · 图片可点击放大 · Esc 收起目录、备注或图片</p>
  <aside id="slide-toc" aria-label="幻灯片目录" hidden><h2>幻灯片目录</h2><ol>{"".join(contents)}</ol></aside>
  <dialog id="image-lightbox" aria-label="放大图片">
    <button id="close-image-lightbox" type="button" aria-label="关闭图片">关闭</button>
    <img alt="">
  </dialog>
</body>
</html>
'''
    output.mkdir(parents=True, exist_ok=True)
    theme = output / "_docforge"
    theme.mkdir(exist_ok=True)
    for name in ("slides.css", "slides.js"):
        (theme / name).write_text(files(__package__).joinpath(name).read_text(encoding="utf-8"), encoding="utf-8")
    (theme / "code.css").write_text(HtmlFormatter().get_style_defs(".codehilite"), encoding="utf-8")
    if assets:
        asset_dir = output / "assets"
        asset_dir.mkdir(exist_ok=True)
        for name, content in assets.items():
            (asset_dir / name).write_bytes(content)
    (output / "index.html").write_text(document, encoding="utf-8")
    return len(pages)


def export_slides(source: Path, output: Path, title: str | None = None) -> Path:
    """生成离线幻灯片并返回入口 HTML 路径。"""
    source = Path(source).resolve()
    output = Path(output).resolve()
    if not source.is_file() or source.suffix.lower() not in _MARKDOWN_SUFFIXES:
        raise ValueError(f"讲稿必须是存在的 Markdown 文件：{source}")
    build_slides(source, output, title)
    return output / "index.html"


__all__ = ["build_slides", "export_slides"]
