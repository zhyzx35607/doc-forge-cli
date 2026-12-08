"""将 Markdown 讲义生成为可离线演示的幻灯片目录。"""

from __future__ import annotations

import hashlib
import html
import re
from importlib.resources import files
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from pygments.formatters import HtmlFormatter

from doc_forge.render import _inline_text, _make_markdown

_NOTES = re.compile(r"<!--\s*notes:\s*(.*?)-->", re.DOTALL | re.IGNORECASE)


def _pages(tokens: list) -> list[tuple[list, str]]:
    pages = []
    body = []
    notes = []
    for token in tokens:
        if token.type == "hr" and token.level == 0:
            if body:
                pages.append((body, "\n\n".join(notes)))
            body, notes = [], []
            continue
        if token.type == "html_block":
            notes.extend(match.group(1).strip() for match in _NOTES.finditer(token.content))
            token.content = _NOTES.sub("", token.content)
            if not token.content.strip():
                continue
        body.append(token)
    if body:
        pages.append((body, "\n\n".join(notes)))
    return pages


def _images(tokens: list, source: Path, assets: dict[str, bytes]) -> None:
    for token in tokens:
        if token.children:
            _images(token.children, source, assets)
        if token.type != "image":
            continue
        href = token.attrGet("src") or ""
        parsed = urlsplit(href)
        if parsed.scheme == "data":
            continue
        if parsed.scheme or parsed.netloc:
            raise ValueError(f"离线幻灯片需要本地图片，请先下载并使用相对路径：{href}")
        image_path = unquote(parsed.path).lstrip("/") if parsed.path.startswith("/") else unquote(parsed.path)
        source_root = source.parent.resolve()
        image = (source_root / image_path).resolve()
        try:
            image.relative_to(source_root)
        except ValueError as error:
            raise ValueError(f"幻灯片图片路径必须位于讲稿目录内：{href}") from error
        if not parsed.path or not image.is_file():
            raise ValueError(f"找不到幻灯片图片：{href}")
        content = image.read_bytes()
        name = hashlib.sha256(content).hexdigest()[:20] + image.suffix.lower()
        assets[name] = content
        token.attrSet("src", urlunsplit(("", "", quote(f"assets/{name}"), "", parsed.fragment)))


def _page_title(tokens: list, number: int) -> str:
    for index, token in enumerate(tokens[:-1]):
        if token.type == "heading_open" and tokens[index + 1].type == "inline":
            return _inline_text(tokens[index + 1]) or f"第 {number} 页"
    return f"第 {number} 页"


def build_slides(source: Path, output: Path, title: str | None = None) -> int:
    """复制图片和主题，生成 index.html，并返回幻灯片页数。"""
    source, output = source.resolve(), output.resolve()
    if not source.is_file():
        raise ValueError(f"Markdown 讲义文件不存在：{source}")
    if output.exists() and not output.is_dir():
        raise ValueError(f"幻灯片输出位置必须是目录：{output}")
    if title is not None and not title.strip():
        raise ValueError("幻灯片标题不能为空")

    md = _make_markdown()
    # 演示页使用页码锚点；保留 Markdown 渲染器和现有代码高亮。
    md.renderer.rules["heading_open"] = lambda tokens, idx, *_: f"<{tokens[idx].tag}>"
    md.renderer.rules["heading_close"] = lambda tokens, idx, *_: f"</{tokens[idx].tag}>\n"
    pages = _pages(md.parse(source.read_text(encoding="utf-8-sig")))
    if not pages:
        raise ValueError("讲义没有可生成的幻灯片，请添加标题或正文")

    assets: dict[str, bytes] = {}
    sections = []
    contents = []
    for number, (tokens, note) in enumerate(pages, start=1):
        page_title = _page_title(tokens, number)
        if number == 1:
            deck_title = title.strip() if title is not None else page_title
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
        contents.append(
            f'<li><a href="#slide-{number}"{current}>{number}. {html.escape(page_title)}</a></li>'
        )

    document = f'''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(deck_title)}</title>
  <link rel="stylesheet" href="_docforge/slides.css">
  <link rel="stylesheet" href="_docforge/code.css">
  <script src="_docforge/slides.js" defer></script>
</head>
<body class="deck-layout">
  <header class="deck-header"><span>Doc Forge · 离线演示</span><h1 class="deck-title">{html.escape(deck_title)}</h1></header>
  <main id="slides" tabindex="-1" aria-label="幻灯片">{"".join(sections)}</main>
  <nav class="deck-controls" aria-label="演示控制">
    <button id="prev-slide" type="button" disabled>上一页</button>
    <output id="slide-counter" aria-live="polite" aria-atomic="true">1 / {len(pages)}</output>
    <button id="next-slide" type="button">下一页</button>
    <button id="toc-toggle" type="button" aria-controls="slide-toc" aria-expanded="false">目录</button>
    <button id="notes-toggle" type="button" aria-pressed="false">讲者备注</button>
    <button id="print-slides" type="button">打印 / PDF</button>
  </nav>
  <p class="keyboard-help">← → / 空格 翻页 · Home / End 首尾页 · T 目录 · N 讲者备注 · Esc 关闭目录</p>
  <aside id="slide-toc" aria-label="幻灯片目录" hidden><h2>幻灯片目录</h2><ol>{"".join(contents)}</ol></aside>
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
        (output / "assets").mkdir(exist_ok=True)
        for name, content in assets.items():
            (output / "assets" / name).write_bytes(content)
    (output / "index.html").write_text(document, encoding="utf-8")
    return len(pages)
