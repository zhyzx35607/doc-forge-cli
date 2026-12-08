"""Export a Markdown talk as an offline HTML slide deck."""

from __future__ import annotations

import html
import re
import shutil
from importlib.resources import files
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from markdown_it import MarkdownIt
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import TextLexer, get_lexer_by_name
from pygments.util import ClassNotFound


def _markdown() -> tuple[MarkdownIt, HtmlFormatter]:
    formatter = HtmlFormatter(cssclass="codehilite", nowrap=True)

    def code_highlight(code: str, language: str, _attrs: str) -> str:
        try:
            lexer = get_lexer_by_name(language.strip()) if language.strip() else TextLexer()
        except ClassNotFound:
            lexer = TextLexer()
        return '<pre class="codehilite"><code>' + highlight(code, lexer, formatter) + "</code></pre>"

    return MarkdownIt("default", {"html": False, "highlight": code_highlight}), formatter


def _heading_text(tokens: list) -> str:
    for index, token in enumerate(tokens):
        if token.type == "heading_open" and index + 1 < len(tokens):
            inline = tokens[index + 1]
            if inline.type == "inline":
                parts = []
                for child in inline.children or []:
                    if child.type in {"text", "code_inline", "html_inline"}:
                        parts.append(re.sub(r"<[^>]*>", "", child.content))
                    elif child.type in {"softbreak", "hardbreak"}:
                        parts.append(" ")
                return " ".join("".join(parts).split())
    return ""


def _local_image(
    source_root: Path, markdown_path: Path, output: Path, src: str, slide_number: int
) -> str:
    parsed = urlsplit(src)
    if parsed.scheme or parsed.netloc or not parsed.path:
        return src

    raw_path = unquote(parsed.path)
    image = (source_root / raw_path.lstrip("/")) if raw_path.startswith("/") else (markdown_path.parent / raw_path)
    image = image.resolve()
    try:
        relative = image.relative_to(source_root)
    except ValueError as error:
        raise ValueError(f"第 {slide_number} 页的图片路径必须位于讲稿目录内：{src}") from error
    if not image.is_file():
        raise ValueError(f"第 {slide_number} 页引用的图片不存在：{src}")

    destination = output / "assets" / "images" / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(image, destination)
    copied_path = "assets/images/" + quote(relative.as_posix(), safe="/-._~")
    return urlunsplit(("", "", copied_path, parsed.query, parsed.fragment))


def _rewrite_images(tokens: list, source_root: Path, markdown_path: Path, output: Path, slide_number: int) -> None:
    for token in tokens:
        if token.type == "inline":
            for child in token.children or []:
                if child.type == "image" and child.attrGet("src") is not None:
                    child.attrSet(
                        "src",
                        _local_image(
                            source_root,
                            markdown_path,
                            output,
                            child.attrGet("src"),
                            slide_number,
                        ),
                    )


def _slides(tokens: list) -> list[list]:
    result: list[list] = []
    current: list = []
    for token in tokens:
        if token.type == "hr" and token.level == 0:
            if current:
                result.append(current)
                current = []
        else:
            current.append(token)
    if current:
        result.append(current)
    return result


def export_slides(source: Path, output: Path, title: str | None = None) -> Path:
    """Render one Markdown file as an HTML presentation and copy its local assets."""
    source = Path(source).resolve()
    output = Path(output).resolve()
    if not source.is_file() or source.suffix.lower() not in {".md", ".markdown", ".mdown"}:
        raise ValueError(f"讲稿必须是存在的 Markdown 文件：{source}")
    if source == output or source in output.parents or output in source.parents:
        raise ValueError("导出目录必须位于讲稿文件及其父目录之外")
    deck_title = title.strip() if title is not None else source.stem.replace("-", " ").replace("_", " ")
    if not deck_title:
        raise ValueError("演示标题不能为空")

    markdown_root = source.parent
    md, formatter = _markdown()
    page_tokens = _slides(md.parse(source.read_text(encoding="utf-8")))
    if not page_tokens:
        raise ValueError("讲稿中没有可导出的幻灯片内容")

    output.mkdir(parents=True, exist_ok=True)
    pages: list[tuple[str, str]] = []
    env: dict = {}
    for number, tokens in enumerate(page_tokens, 1):
        _rewrite_images(tokens, markdown_root, source, output, number)
        heading = _heading_text(tokens) or f"第 {number} 页"
        content = md.renderer.render(tokens, md.options, env)
        pages.append((heading, content))

    assets = output / "assets"
    assets.mkdir(exist_ok=True)
    resource_root = files("doc_forge.slides_assets")
    (assets / "player.css").write_text(resource_root.joinpath("player.css").read_text(encoding="utf-8"), encoding="utf-8")
    (assets / "player.js").write_text(resource_root.joinpath("player.js").read_text(encoding="utf-8"), encoding="utf-8")
    (assets / "code.css").write_text(formatter.get_style_defs(".codehilite"), encoding="utf-8")

    toc = "\n".join(
        f'<li><a href="#slide-{number}">{html.escape(heading)}</a></li>'
        for number, (heading, _content) in enumerate(pages, 1)
    )
    slide_html = "\n".join(
        f'<section class="slide" id="slide-{number}" aria-label="第 {number} 页，共 {len(pages)} 页">{content}</section>'
        for number, (_heading, content) in enumerate(pages, 1)
    )
    document = f'''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(deck_title)}</title>
  <link rel="stylesheet" href="assets/player.css">
  <link rel="stylesheet" href="assets/code.css">
  <script src="assets/player.js" defer></script>
</head>
<body>
  <div class="player-shell">
    <header class="player-header"><h1 class="deck-title">{html.escape(deck_title)}</h1></header>
    <div class="player-bar" role="toolbar" aria-label="幻灯片播放控制">
      <button type="button" data-action="toc" aria-controls="toc" aria-expanded="false">目录</button>
      <button type="button" data-action="prev">上一页</button>
      <span id="page-indicator" aria-live="polite">第 1 页 / {len(pages)} 页</span>
      <button type="button" data-action="next">下一页</button>
      <button type="button" data-action="print">打印</button>
      <span class="keyboard-hint">使用 ← → 翻页</span>
    </div>
    <nav id="toc" aria-label="幻灯片目录" hidden><h2>目录</h2><ol>{toc}</ol></nav>
    <main id="slides">{slide_html}</main>
  </div>
</body>
</html>
'''
    index = output / "index.html"
    index.write_text(document, encoding="utf-8")
    return index


__all__ = ["export_slides"]
