"""Export a Markdown document as an offline, printable PDF."""

from __future__ import annotations

import html
import re
import shutil
import subprocess
from collections.abc import Iterable
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from pygments.formatters import HtmlFormatter
from markdown_it.token import Token

from doc_forge.render import _inline_text, _make_markdown, _set_heading_ids

_PAGE_SIZES_MM = {
    "A3": (297, 420), "A4": (210, 297), "A5": (148, 210),
    "LETTER": (215.9, 279.4), "LEGAL": (215.9, 355.6),
}
_MARGIN_TOKEN = re.compile(r"(?:0|(?:\d+(?:\.\d*)?|\.\d+)(?:mm|cm|in|pt|pc|px))", re.IGNORECASE)
_CHINESE_FONT_NAMES = (
    "Noto Sans CJK SC", "Source Han Sans SC", "Source Han Serif SC", "WenQuanYi Zen Hei",
    "AR PL UKai CN", "AR PL UMing CN", "Droid Sans Fallback", "SimHei", "Microsoft YaHei",
)


def _read_font_families() -> set[str]:
    """Read installed font families when Fontconfig is available."""
    fc_list = shutil.which("fc-list")
    if not fc_list:
        return set()
    try:
        result = subprocess.run([fc_list, "--format", "%{family}\n"], check=True,
                                capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return set()
    return {family.strip().casefold() for line in result.stdout.splitlines() for family in line.split(",")}


def _length_mm(value: str) -> float:
    if value == "0":
        return 0
    number = float(re.match(r"(?:\d+(?:\.\d*)?|\.\d+)", value).group())
    unit = re.search(r"[a-z]+$", value, re.IGNORECASE).group().lower()
    return number * {"mm": 1, "cm": 10, "in": 25.4, "pt": 25.4 / 72,
                    "pc": 25.4 / 6, "px": 25.4 / 96}[unit]


def _validate_margin(margin: str) -> tuple[str, tuple[float, float, float, float]]:
    parts = margin.split()
    if not 1 <= len(parts) <= 4 or any(not _MARGIN_TOKEN.fullmatch(part) for part in parts):
        raise ValueError("页边距请使用 1 至 4 个非负长度值，例如 20mm 或 15mm 20mm")
    values = [_length_mm(part) for part in parts]
    if len(values) == 1:
        top = right = bottom = left = values[0]
    elif len(values) == 2:
        top = bottom = values[0]
        right = left = values[1]
    elif len(values) == 3:
        top, right, bottom = values
        left = right
    else:
        top, right, bottom, left = values
    return " ".join(parts), (top, right, bottom, left)


def _heading_tokens(tokens: Iterable[Token]) -> list[tuple[int, str, str]]:
    headings = []
    for index, token in enumerate(tokens):
        if token.type == "heading_open" and index + 1 < len(tokens):
            inline = tokens[index + 1]
            if inline.type == "inline":
                headings.append((int(token.tag[1]), token.meta.get("slug", "section"), _inline_text(inline)))
    return headings


class _ResourceParser(HTMLParser):
    """Validate and rewrite local image URLs in rendered Markdown HTML."""

    _RESOURCE_ATTRIBUTES = {"img": {"src"}, "source": {"src"}, "video": {"poster"}}

    def __init__(self, source_dir: Path, headings: list[tuple[int, str, str]]) -> None:
        super().__init__(convert_charrefs=False)
        self.source_dir = source_dir
        self.aliases: dict[str, str] = {}
        for _, ident, label in headings:
            self.aliases[ident] = ident
            self.aliases.setdefault(label, ident)
        self.parts: list[str] = []

    def _resource(self, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme == "data":
            return value
        if parsed.scheme and parsed.scheme.lower() != "file":
            raise ValueError(f"PDF 仅嵌入本地图片，无法离线读取：{value}")
        if parsed.netloc not in {"", "localhost"}:
            raise ValueError(f"不支持网络路径图片：{value}")
        path = Path(unquote(parsed.path)) if parsed.scheme else self.source_dir / unquote(parsed.path)
        path = path.resolve()
        if not path.is_file():
            raise ValueError(f"图片文件不存在：{path}")
        return path.as_uri()

    def _render_start(self, tag: str, attrs: list[tuple[str, str | None]], ending: str) -> None:
        rendered = []
        for name, value in attrs:
            if value is not None and name in self._RESOURCE_ATTRIBUTES.get(tag, set()):
                value = self._resource(value)
            elif value is not None and tag == "a" and name == "href":
                parsed = urlsplit(value)
                if not parsed.scheme and not parsed.netloc and not parsed.path and parsed.fragment:
                    ident = self.aliases.get(unquote(parsed.fragment))
                    if ident:
                        value = f"#{ident}"
            rendered.append(f' {name}="{html.escape(value if value is not None else name, quote=True)}"')
        self.parts.append(f"<{tag}{''.join(rendered)}{ending}")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._render_start(tag, attrs, ">")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._render_start(tag, attrs, " />")

    def handle_endtag(self, tag: str) -> None:
        self.parts.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def handle_entityref(self, name: str) -> None:
        self.parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        self.parts.append(f"&#{name};")

    def handle_comment(self, data: str) -> None:
        self.parts.append(f"<!--{data}-->")


def _body_with_local_resources(markup: str, source_dir: Path,
                               headings: list[tuple[int, str, str]]) -> str:
    parser = _ResourceParser(source_dir, headings)
    parser.feed(markup)
    parser.close()
    return "".join(parser.parts)


def _validate_font(font: Path | None) -> Path | None:
    if font is None:
        return None
    path = Path(font).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"中文字体文件不存在：{path}")
    if path.suffix.lower() not in {".ttf", ".otf", ".ttc", ".otc"}:
        raise ValueError("中文字体文件必须是 TTF、OTF、TTC 或 OTC 格式")
    return path


def _pdf_css(page_size: str, margin: str, page_margins: tuple[float, float, float, float],
             font: Path | None) -> str:
    from importlib.resources import files
    print_css = files("doc_forge.pdf_export").joinpath("print.css").read_text(encoding="utf-8")
    size, *orientation = page_size.split()
    page_width, page_height = _PAGE_SIZES_MM[size]
    if orientation == ["LANDSCAPE"]:
        page_height = page_width
    top, _, bottom, _ = page_margins
    image_height = max(1, page_height - top - bottom - 10)
    font_family = "'Noto Sans CJK SC', 'Source Han Sans SC', 'WenQuanYi Zen Hei', sans-serif"
    font_face = ""
    if font:
        font_face = f"@font-face {{ font-family: 'DocForgeCustom'; src: url('{font.as_uri()}'); }}"
        font_family = "'DocForgeCustom', " + font_family
    pygments = HtmlFormatter(cssclass="codehilite").get_style_defs(".codehilite")
    return (f"{font_face}\n{print_css}\n"
            f"@page {{ size: {page_size}; margin: {margin}; }}\n"
            f"body {{ font-family: {font_family}; }}\n"
            f"pre, code {{ font-family: 'DejaVu Sans Mono', 'Liberation Mono', {font_family}; }}\n"
            f"main.document img {{ max-height: {image_height:.2f}mm; }}\n{pygments}")


def _html_document(title: str, body: str, headings: list[tuple[int, str, str]],
                   explicit_title: str | None) -> str:
    toc = ""
    if headings:
        items = "".join(
            f'<li class="toc-level-{level}"><a href="#{html.escape(ident, quote=True)}">{html.escape(label)}</a></li>'
            for level, ident, label in headings
        )
        toc = f'<nav class="toc"><h2>目录</h2><ol>{items}</ol></nav>'
    display_title = ""
    if explicit_title:
        display_title = f'<header class="document-header"><p class="document-title">{html.escape(explicit_title)}</p></header>'
    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            f'<title>{html.escape(title)}</title><meta name="author" content="Doc Forge">'
            f'</head><body>{display_title}{toc}<main class="document">{body}</main></body></html>')


def export_pdf(source: Path, output: Path, title: str | None = None,
               page_size: str = "A4", margin: str = "20mm",
               font: Path | None = None) -> tuple[Path, list[str]]:
    """Render a Markdown file to a self-contained PDF with a clickable contents page."""
    source = Path(source).expanduser().resolve()
    output = Path(output).expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"Markdown 源文件不存在：{source}")
    if source.suffix.lower() not in {".md", ".markdown", ".mdown"}:
        raise ValueError("PDF 源文件必须是 Markdown 文件")
    if output.suffix.lower() != ".pdf":
        raise ValueError("PDF 输出文件名必须以 .pdf 结尾")
    if source == output:
        raise ValueError("PDF 输出文件不能覆盖 Markdown 源文件")
    page_parts = page_size.strip().upper().split()
    if (not page_parts or page_parts[0] not in _PAGE_SIZES_MM
            or len(page_parts) > 2
            or (len(page_parts) == 2 and page_parts[1] not in {"PORTRAIT", "LANDSCAPE"})):
        raise ValueError("纸张大小请选择 A3、A4、A5、Letter 或 Legal，横向可写 A4 landscape")
    page_size = " ".join(page_parts)
    margin_css, page_margins = _validate_margin(margin)
    page_width, page_height = _PAGE_SIZES_MM[page_parts[0]]
    if page_parts[1:] == ["LANDSCAPE"]:
        page_width, page_height = page_height, page_width
    top, right, bottom, left = page_margins
    if left + right >= page_width or top + bottom >= page_height:
        raise ValueError("页边距总和必须小于纸张的宽度和高度")
    renderer = _make_markdown(locale="zh")
    tokens = renderer.parse(source.read_text(encoding="utf-8"))
    detected_title, _ = _set_heading_ids(tokens)
    headings = _heading_tokens(tokens)
    body = renderer.renderer.render(tokens, renderer.options, {})
    body = _body_with_local_resources(body, source.parent, headings)
    explicit_title = title.strip() if title is not None else None
    if explicit_title is not None and not explicit_title:
        raise ValueError("PDF 标题不能为空")
    final_title = explicit_title or detected_title or source.stem.replace("_", " ").replace("-", " ")
    selected_font = _validate_font(font)
    try:
        from weasyprint import CSS, HTML
        from weasyprint.text.fonts import FontConfiguration
        try:
            from weasyprint.urls import URLFetcher
        except ImportError:
            from weasyprint.urls import default_url_fetcher

            fetch_local_url = default_url_fetcher
        else:
            fetcher = URLFetcher(allowed_protocols={"file", "data"})
            fetch_local_url = fetcher.fetch
    except ImportError as error:
        raise ValueError("生成 PDF 需要 WeasyPrint，请使用 uv sync 安装项目依赖") from error
    warnings: list[str] = []
    if selected_font is None:
        installed = _read_font_families()
        if installed and not any(name.casefold() in family for name in _CHINESE_FONT_NAMES for family in installed):
            warnings.append("未检测到常见中文字体，PDF 可能无法正常显示中文，请安装思源黑体或文泉驿正黑。")
    output.parent.mkdir(parents=True, exist_ok=True)
    markup = _html_document(final_title, body, headings, explicit_title)

    def local_url_fetcher(url: str):
        if urlsplit(url).scheme.lower() not in {"file", "data"}:
            raise ValueError(f"PDF 离线渲染不加载网络资源：{url}")
        return fetch_local_url(url)

    try:
        font_config = FontConfiguration()
        HTML(string=markup, base_url=source.parent.as_uri(), url_fetcher=local_url_fetcher).write_pdf(
            target=str(output),
            font_config=font_config,
            stylesheets=[CSS(string=_pdf_css(page_size, margin_css, page_margins, selected_font),
                             font_config=font_config, url_fetcher=local_url_fetcher)],
        )
    except (OSError, ValueError) as error:
        raise ValueError(f"PDF 生成失败：{error}") from error
    return output, warnings
