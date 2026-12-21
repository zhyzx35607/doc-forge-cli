from __future__ import annotations

import base64
import subprocess
import sys
import warnings
from dataclasses import dataclass
from html import escape as html_escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, unquote_to_bytes, urlsplit

import pytest

from doc_forge.html_export import _portable_page_stem, export_html, export_html_bundle


@dataclass
class _Element:
    tag: str
    attrs: dict[str, str | None]
    text: str = ""


class _Document(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[_Element] = []
        self.stack: list[_Element] = []
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        element = _Element(tag, dict(attrs))
        self.elements.append(element)
        if tag not in {
            "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
            "meta", "param", "source", "track", "wbr",
        }:
            self.stack.append(element)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.elements.append(_Element(tag, dict(attrs)))

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data: str) -> None:
        for element in self.stack:
            element.text += data

    def tagged(self, tag: str) -> list[_Element]:
        return [element for element in self.elements if element.tag == tag]


def _read_document(output: Path) -> _Document:
    return _Document(output.read_text(encoding="utf-8"))


def _run_html(source: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "html", str(source), *arguments],
        cwd=Path(__file__).resolve().parents[1],
        text=True,
        capture_output=True,
        check=False,
    )


def test_html_export_preserves_chinese_markdown_and_unique_heading_anchors(
    tmp_path: Path,
) -> None:
    source = tmp_path / "中文手册.md"
    source.write_text(
        "# 离线阅读指南\n\n这是中文正文，包含 **重点内容** 和 `页内代码`。\n\n"
        "[跳到重复章节](#%E9%87%8D%E5%A4%8D%E7%AB%A0%E8%8A%82)\n\n"
        "## 重复章节\n\n- 无序项目\n- 第二个项目\n\n"
        "1. 第一步\n2. 第二步\n\n"
        '```python\nprint("离线代码示例")\n```\n\n'
        "| 栏目 | 状态 |\n| --- | --- |\n| 正文 | 已完成 |\n\n"
        "## 重复章节\n\n第二处重复章节内容。\n\n"
        "## 后缀碰撞\n\n## 后缀碰撞\n\n### 后缀碰撞-1\n\n"
        "### !!!\n\n### ???\n",
        encoding="utf-8",
    )
    output = tmp_path / "交付目录" / "阅读指南.html"

    result = export_html(source, output)

    assert isinstance(result, Path)
    assert result.resolve() == output.resolve()
    page = _read_document(output)
    assert page.tagged("html") and page.tagged("head") and page.tagged("body")
    assert any("离线阅读指南" in element.text for element in page.tagged("title"))
    assert any("离线阅读指南" in element.text for element in page.tagged("h1"))
    assert page.tagged("ul") and page.tagged("ol")
    assert any("无序项目" in element.text for element in page.tagged("li"))
    assert any("离线代码示例" in element.text for element in page.tagged("pre"))
    assert page.tagged("code") and page.tagged("strong")
    assert page.tagged("table")
    assert any("栏目" in element.text for element in page.tagged("th"))
    assert any("已完成" in element.text for element in page.tagged("td"))
    headings = [element for element in page.tagged("h2") if "重复章节" in element.text]
    assert len(headings) == 2
    heading_ids = [element.attrs.get("id") for element in headings]
    assert all(heading_ids) and len(set(heading_ids)) == 2
    all_ids = [element.attrs["id"] for element in page.elements if element.attrs.get("id")]
    assert len(all_ids) == len(set(all_ids)), "导出的页面不能包含重复标识"
    local_fragments = {
        unquote(target.fragment)
        for element in page.tagged("a")
        if (href := element.attrs.get("href"))
        and not (target := urlsplit(href)).scheme
        and not target.netloc
        and not target.path
        and target.fragment
    }
    assert local_fragments and local_fragments <= set(all_ids)
    assert set(heading_ids) <= local_fragments, "重复标题都应有可跳转的页内锚点"
    assert {
        element.attrs.get("id")
        for element in page.elements
        if element.tag in {"h1", "h2", "h3"}
    } <= local_fragments, "标题后缀冲突或标题不含文字时也应生成有效锚点"


def test_html_manual_escapes_title_and_keeps_duplicate_chinese_links_and_fallbacks(
    tmp_path: Path,
) -> None:
    first = tmp_path / "开篇.md"
    second = tmp_path / "无主标题.md"
    first.write_text(
        "# 相同章节\n\n[跳到本篇详情](#详情) [跳到下一篇](无主标题.md#详情) "
        "[跳到下一篇篇章](无主标题.md#无主标题)\n\n"
        "[外部参考](https://example.org/guide?q=1&lang=zh#part)\n\n## 详情\n",
        encoding="utf-8",
    )
    second.write_text("## 详情\n\n没有一级标题的篇章。\n", encoding="utf-8")
    output = tmp_path / "手册.html"
    title = '客户 <培训> & "手册"'

    export_html([first, second], output, toc=True, title=title, manual=True)

    markup = output.read_text(encoding="utf-8")
    page = _read_document(output)
    visible_header = next(
        element for element in page.tagged("header")
        if "manual-header" in (element.attrs.get("class") or "").split()
    )
    assert title in visible_header.text
    assert f"<title>{html_escape(title)}</title>" in markup
    chapter_headings = [heading.text.removesuffix("#") for heading in page.tagged("h1")]
    assert chapter_headings == [title, "相同章节", "无主标题"]
    headings = [element for element in page.tagged("h2") if element.text == "详情#"]
    assert len(headings) == 2
    heading_ids = [element.attrs["id"] for element in headings]
    assert len(set(heading_ids)) == 2
    local_links = [
        unquote(urlsplit(element.attrs.get("href") or "").fragment)
        for element in page.tagged("a")
        if element.text in {"跳到本篇详情", "跳到下一篇", "跳到下一篇篇章"}
    ]
    fallback_id = next(heading.attrs["id"] for heading in page.tagged("h1") if heading.text == "无主标题#")
    assert local_links == [heading_ids[0], heading_ids[1], fallback_id]
    assert {heading_ids[0], heading_ids[1]} <= {
        unquote(urlsplit(element.attrs.get("href") or "").fragment)
        for element in page.tagged("a")
        if element.text == "详情"
    }
    identifiers = [element.attrs["id"] for element in page.elements if element.attrs.get("id")]
    assert len(identifiers) == len(set(identifiers))
    external_links = [element for element in page.tagged("a") if element.text.startswith("外部参考")]
    assert len(external_links) == 1
    assert external_links[0].attrs["href"] == "https://example.org/guide?q=1&lang=zh#part"
    assert external_links[0].text == "外部参考（外部链接）"
    assert set((external_links[0].attrs["rel"] or "").split()) == {"noopener", "noreferrer"}


def test_html_manual_print_styles_and_plain_untitled_compatibility(tmp_path: Path) -> None:
    source = tmp_path / "无标题文档.md"
    source.write_text(
        "没有一级标题。\n\n```text\n" + "无空格" * 400 + "\n```\n\n"
        "| 列 | 内容 |\n| --- | --- |\n| 长内容 | " + "无空格" * 100 + " |\n",
        encoding="utf-8",
    )
    plain_output = tmp_path / "普通.html"

    export_html(source, plain_output)

    plain_page = _read_document(plain_output)
    assert not plain_page.tagged("header")
    assert not plain_page.tagged("h1")
    assert plain_page.tagged("title")[0].text == "无标题文档"

    manual_output = tmp_path / "打印.html"
    export_html(source, manual_output, toc=True, title="打印手册", manual=True)

    manual_page = _read_document(manual_output)
    assert any(element.text == "打印手册" for element in manual_page.tagged("title"))
    assert any(element.text == "无标题文档#" for element in manual_page.tagged("h1"))
    assert manual_page.tagged("nav")
    styles = "".join(element.text for element in manual_page.tagged("style"))
    print_styles = styles.split("@media print {", 1)[1]
    for expected in (
        ".heading-anchor, .manual-actions", "display: none !important", "overflow-wrap: anywhere",
        "word-break: break-word", "thead { display: table-header-group; }",
        "tr { break-inside: avoid; }", "break-inside: auto", "img { max-width: 100%",
        "white-space: pre-wrap", "pre code, pre code span", "overflow: visible",
        "table-layout: fixed", "object-fit: contain",
    ):
        assert expected in print_styles
    assert "pre { break-inside: avoid" not in print_styles


def test_html_manual_fallback_heading_does_not_change_existing_local_link_targets(
    tmp_path: Path,
) -> None:
    source = tmp_path / "步骤.md"
    source.write_text(
        "## 步骤\n\n[篇内跳转](#步骤) [文件跳转](步骤.md#步骤)\n",
        encoding="utf-8",
    )
    output = tmp_path / "手册.html"

    export_html(source, output, toc=True, manual=True)

    page = _read_document(output)
    detail = next(heading for heading in page.tagged("h2") if heading.text == "步骤#")
    fallback = next(heading for heading in page.tagged("h1") if heading.attrs.get("id"))
    assert fallback.attrs["id"] != detail.attrs["id"]
    assert [
        unquote(urlsplit(element.attrs.get("href") or "").fragment)
        for element in page.tagged("a")
        if element.text in {"篇内跳转", "文件跳转"}
    ] == [detail.attrs["id"], detail.attrs["id"]]


def test_html_manual_fallback_filename_is_literal_text(tmp_path: Path) -> None:
    label = "篇章 <示例> & [索引]"
    source = tmp_path / f"{label}.md"
    source.write_text("没有 Markdown 标题。\n", encoding="utf-8")
    output = tmp_path / "手册.html"

    export_html(source, output, toc=True, manual=True)

    page = _read_document(output)
    assert [heading.text.removesuffix("#") for heading in page.tagged("h1")] == [label, label]
    assert any(element.text == label for element in page.tagged("a"))
    assert not page.tagged("示例")


@pytest.mark.parametrize("title", ["", " \t\n", 123], ids=["空标题", "空白标题", "非文本标题"])
def test_html_export_rejects_invalid_title_without_replacing_output(
    tmp_path: Path, title: str | int,
) -> None:
    source = tmp_path / "原稿.md"
    original = "# 保留原稿\n"
    source.write_text(original, encoding="utf-8")
    output = tmp_path / "手册.html"
    existing = "<p>已有成品</p>\n"
    output.write_text(existing, encoding="utf-8")

    with pytest.raises(ValueError, match="标题"):
        export_html(source, output, title=title, manual=True)

    assert source.read_text(encoding="utf-8") == original
    assert output.read_text(encoding="utf-8") == existing
    assert set(tmp_path.iterdir()) == {source, output}


def test_html_export_embeds_url_encoded_chinese_image_without_sidecar_files(
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "输入目录"
    image = source_dir / "图片 空间" / "路线 图.png"
    image.parent.mkdir(parents=True)
    image_bytes = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
    )
    image.write_bytes(image_bytes)
    source = source_dir / "嵌图说明.md"
    image_url = quote(image.relative_to(source_dir).as_posix())
    source.write_text(f"# 随文件携带图片\n\n![路线图]({image_url})\n", encoding="utf-8")
    output = tmp_path / "独立交付" / "嵌图说明.html"
    source_bytes = source.read_bytes()

    export_html(source, output)

    assert source.read_bytes() == source_bytes, "导出不能改写 Markdown 原稿"
    assert image.read_bytes() == image_bytes, "内嵌图片不能改写原始图片"
    source.unlink()
    image.unlink()

    page = _read_document(output)
    images = page.tagged("img")
    assert len(images) == 1 and images[0].attrs.get("alt") == "路线图"
    image_source = images[0].attrs.get("src") or ""
    metadata, separator, payload = image_source.partition(",")
    assert separator and metadata.startswith("data:image/png"), "本地图片应内嵌到页面"
    embedded = (
        base64.b64decode(payload, validate=True)
        if ";base64" in metadata
        else unquote_to_bytes(payload)
    )
    assert embedded == image_bytes
    assert list(output.parent.rglob("*")) == [output], "交付时只需一个 HTML 文件"
    assert all(not element.attrs.get("src") for element in page.tagged("script"))
    assert not any(
        "stylesheet" in (element.attrs.get("rel") or "").split()
        and element.attrs.get("href")
        for element in page.tagged("link")
    ), "页面样式不能依赖旁置文件或网络"


@pytest.mark.parametrize("bundle", [False, True], ids=["单文件", "文档包"])
@pytest.mark.parametrize(
    ("inner_target", "inner_alt"),
    [
        ("missing.svg", "描述内嵌图"),
        ("https://example.org/inner.svg", "网络描述"),
        ("inner.svg", "描述内嵌图"),
    ],
    ids=["缺失本地图", "远程图", "现有本地图"],
)
def test_html_export_treats_nested_alt_images_as_description_only(
    tmp_path: Path, bundle: bool, inner_target: str, inner_alt: str,
) -> None:
    image_bytes = b'<svg xmlns="http://www.w3.org/2000/svg"><title>outer</title></svg>'
    (tmp_path / "real.svg").write_bytes(image_bytes)
    if inner_target == "inner.svg":
        (tmp_path / inner_target).write_bytes(
            b'<svg xmlns="http://www.w3.org/2000/svg"><title>inner</title></svg>'
        )
    source = tmp_path / "图片描述.md"
    source.write_text(
        f"![正文 ![{inner_alt}]({inner_target})](real.svg)\n", encoding="utf-8",
    )

    output = (
        export_html_bundle(source, tmp_path / "文档包")
        if bundle else export_html(source, tmp_path / "图片描述.html")
    )

    images = _read_document(output).tagged("img")
    assert len(images) == 1
    assert images[0].attrs.get("alt") == f"正文 {inner_alt}"
    image_source = images[0].attrs.get("src") or ""
    if bundle:
        bundled_images = list((output.parent / "_images").iterdir())
        assert len(bundled_images) == 1
        assert output.parent / unquote(image_source) == bundled_images[0]
        assert bundled_images[0].read_bytes() == image_bytes
    else:
        metadata, separator, payload = image_source.partition(",")
        assert separator and metadata.startswith("data:image/svg+xml")
        embedded = (
            base64.b64decode(payload, validate=True)
            if ";base64" in metadata
            else unquote_to_bytes(payload)
        )
        assert embedded == image_bytes


def test_html_export_marks_external_links_in_chinese(tmp_path: Path) -> None:
    source = tmp_path / "参考资料.md"
    target = "https://example.org/guide"
    source.write_text(f"# 参考资料\n\n[参考文献]({target})\n", encoding="utf-8")
    output = tmp_path / "参考资料.html"

    export_html(source, output)

    page = _read_document(output)
    links = [element for element in page.tagged("a") if element.attrs.get("href") == target]
    assert len(links) == 1
    labels = " ".join(
        [element.text for element in page.tagged("body")]
        + [str(value) for value in links[0].attrs.values() if value]
    )
    assert any(
        marker in labels for marker in ("外链", "外部链接", "需联网", "需要联网", "联网访问")
    ), "外部链接应有明确的中文联网提示"


def test_html_export_labels_remote_images_without_loading_them(tmp_path: Path) -> None:
    source = tmp_path / "外部图片.md"
    target = "https://example.org/route.svg"
    source.write_text(f"# 外部图片说明\n\n![在线路线图]({target})\n", encoding="utf-8")
    output = tmp_path / "外部图片.html"

    export_html(source, output)

    page = _read_document(output)
    assert not any(
        urlsplit(element.attrs.get("src") or "").scheme in {"http", "https"}
        for element in page.elements
    ), "离线页面不能自动请求网络图片"
    assert any(element.attrs.get("href") == target for element in page.tagged("a"))
    body = " ".join(element.text for element in page.tagged("body"))
    assert "在线路线图" in body
    assert any(marker in body for marker in ("外部图片", "联网"))


@pytest.mark.parametrize(
    "target",
    [
        "javascript:alert",
        "JaVaScRiPt:alert",
        "java&#x73;cript:alert",
        "vbscript:msgbox",
        "VbScRiPt:msgbox",
        "vb&#x73;cript:msgbox",
        "data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==",
    ],
)
def test_html_export_does_not_turn_unsafe_images_or_wrappers_into_active_links(
    tmp_path: Path, target: str,
) -> None:
    source = tmp_path / "危险图片链接.md"
    source.write_text(
        f"# 图片协议安全\n\n![危险图片]({target})\n\n"
        f"[![包装危险图片]({target})](https://example.org/guide)\n\n"
        f"[![正常图片](https://example.org/route.svg)]({target})\n",
        encoding="utf-8",
    )
    output = tmp_path / "危险图片链接.html"

    export_html(source, output)

    page = _read_document(output)
    assert not page.tagged("img"), "不安全协议图片和网络图片均不能成为自动加载资源"
    assert all(
        urlsplit(value).scheme.lower() not in {"javascript", "vbscript", "data"}
        for element in page.elements
        for attribute, value in element.attrs.items()
        if attribute in {"href", "src"} and value
    ), "危险图片协议及其点击包装不能生成可执行链接"
    body = " ".join(element.text for element in page.tagged("body"))
    assert all(label in body for label in ("危险图片", "包装危险图片", "正常图片"))


@pytest.mark.parametrize(
    "target",
    [
        "ftp://example.org/route.svg",
        "mailto:reader@example.org",
        "tel:+12025550123",
        "custom:offline-route",
    ],
)
def test_html_export_does_not_make_unsupported_image_protocols_clickable(
    tmp_path: Path, target: str,
) -> None:
    source = tmp_path / "特殊图片协议.md"
    source.write_text(f"# 特殊图片协议\n\n![特殊图片]({target})\n", encoding="utf-8")
    output = tmp_path / "特殊图片协议.html"

    export_html(source, output)

    page = _read_document(output)
    assert not page.tagged("img"), "不支持协议的图片不能成为自动加载资源"
    assert not any(
        element.attrs.get("href") == target for element in page.tagged("a")
    ), "不支持协议的图片不能被转换为可点击链接"
    body = " ".join(element.text for element in page.tagged("body"))
    assert "特殊图片" in body
    assert "不支持此协议" in body


@pytest.mark.parametrize(
    "target",
    [
        "https://example.org/route.svg",
        "//example.org/route.svg",
        "ftp://example.org/route.svg",
    ],
)
def test_html_export_keeps_one_safe_link_around_remote_image(
    tmp_path: Path, target: str,
) -> None:
    source = tmp_path / "点击图片.md"
    destination = "https://example.org/guide"
    source.write_text(
        f"# 点击图片\n\n[![网络路线图]({target})]({destination})\n",
        encoding="utf-8",
    )
    output = tmp_path / "点击图片.html"

    export_html(source, output)

    page = _read_document(output)
    assert not page.tagged("img"), "包装后的网络图片也不能自动加载"
    links = [
        element for element in page.tagged("a")
        if not (element.attrs.get("href") or "").startswith("#")
    ]
    assert len(links) == 1, "网络图片提示不能在原有点击链接内再嵌套链接"
    assert links[0].attrs.get("href") == destination
    assert "网络路线图" in links[0].text
    assert any(marker in links[0].text for marker in ("外部图片", "联网"))


def test_html_export_accepts_data_images_and_embeds_local_svg(tmp_path: Path) -> None:
    source = tmp_path / "更多图片.md"
    png_payload = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
    )
    svg = tmp_path / "中文路线.svg"
    svg_content = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
        '<title>中文路线图</title><circle cx="8" cy="8" r="6"/></svg>'
    )
    svg.write_text(svg_content, encoding="utf-8")
    source.write_text(
        f"# 更多离线图片\n\n![已有内嵌位图](data:image/png;base64,{png_payload})\n\n"
        f"![本地矢量图]({quote(svg.name)})\n",
        encoding="utf-8",
    )
    output = tmp_path / "更多图片.html"

    export_html(source, output)

    page = _read_document(output)
    images = {element.attrs.get("alt"): element for element in page.tagged("img")}
    assert set(images) == {"已有内嵌位图", "本地矢量图"}
    expected = {
        "已有内嵌位图": ("image/png", base64.b64decode(png_payload)),
        "本地矢量图": ("image/svg+xml", svg_content.encode("utf-8")),
    }
    for label, (media_type, content) in expected.items():
        metadata, separator, payload = (images[label].attrs.get("src") or "").partition(",")
        assert separator and metadata.startswith(f"data:{media_type}")
        embedded = base64.b64decode(payload) if ";base64" in metadata else unquote_to_bytes(payload)
        assert embedded == content
    assert not page.tagged("svg") and not page.tagged("script")


def test_html_export_does_not_activate_raw_html_or_inline_handlers(tmp_path: Path) -> None:
    source = tmp_path / "安全正文.md"
    source.write_text(
        "# 安全正文\n\n"
        '<script>window.危险脚本标记 = "不应执行";</script>\n\n'
        '<div onclick="alert(\'不应执行\')">原始内容</div>\n\n'
        '<img src="不存在.png" onerror="alert(\'不应执行\')">\n\n'
        '<a href="javascript:alert(\'不应执行\')">危险跳转</a>\n\n'
        '<svg onload="alert(\'不应执行\')"></svg>\n\n'
        "[危险链接](javascript:alert)\n\n"
        '```html\n<script>alert("代码示例不应执行")</script>\n```\n',
        encoding="utf-8",
    )
    output = tmp_path / "安全正文.html"

    export_html(source, output)

    page = _read_document(output)
    assert any("安全正文" in element.text for element in page.tagged("h1"))
    assert all("危险脚本标记" not in element.text for element in page.tagged("script"))
    assert all(
        not attribute.lower().startswith("on")
        for element in page.elements
        for attribute in element.attrs
    ), "原始 HTML 不能留下可执行的事件处理器"
    assert all(
        urlsplit(value).scheme.lower() not in {"javascript", "vbscript"}
        for element in page.elements
        for attribute, value in element.attrs.items()
        if attribute in {"href", "src"} and value
    )
    assert all("代码示例不应执行" not in element.text for element in page.tagged("script"))
    assert any("代码示例不应执行" in element.text for element in page.tagged("code"))


def test_html_export_missing_image_fails_without_output(tmp_path: Path) -> None:
    source = tmp_path / "缺图说明.md"
    source.write_text("# 缺图说明\n\n![缺失图片](不存在.png)\n", encoding="utf-8")
    output = tmp_path / "交付" / "缺图说明.html"

    with pytest.raises((ValueError, OSError)) as error:
        export_html(source, output)

    assert "图片" in str(error.value)
    assert not output.exists(), "缺少图片时不能留下不完整的输出文件"


def test_html_export_refuses_to_overwrite_markdown_source(tmp_path: Path) -> None:
    source = tmp_path / "保留原稿.md"
    content = "# 必须保留的原稿\n\n正文不能被覆盖。\n"
    source.write_text(content, encoding="utf-8")

    with pytest.raises((ValueError, OSError)):
        export_html(source, source)

    assert source.read_text(encoding="utf-8") == content


@pytest.mark.parametrize("output_option", ["--out", "--output", "-o"])
def test_html_cli_accepts_output_options(tmp_path: Path, output_option: str) -> None:
    source = tmp_path / "命令行说明.md"
    source.write_text("# 命令行导出\n\n单篇文档可以直接交付。\n", encoding="utf-8")
    output = tmp_path / "交付结果" / "命令行说明.html"

    result = _run_html(source, output_option, str(output))

    assert result.returncode == 0, result.stderr
    page = _read_document(output)
    assert any("命令行导出" in element.text for element in page.tagged("h1"))


def test_html_cli_rewrites_source_heading_slugs_in_single_page(tmp_path: Path) -> None:
    source = tmp_path / "Résumé.md"
    source.write_text(
        "# Résumé\n\n"
        "[标题链接](#resume) [重复标题链接](#resume-1)\n\n"
        "[已有标题链接](#r%C3%A9sum%C3%A9) [已有重复链接](#résumé-1)\n\n"
        "[含查询链接](?display=wide#resume-1) "
        "[同文件链接](R%C3%A9sum%C3%A9.md?display=wide#resume)\n\n"
        "## Résumé\n",
        encoding="utf-8",
    )
    output = tmp_path / "单页.html"

    result = _run_html(source, "--out", str(output))

    assert result.returncode == 0, result.stderr
    page = _read_document(output)
    identifiers = {
        element.attrs["id"] for element in page.elements if element.attrs.get("id")
    }
    assert identifiers == {"résumé", "résumé-1"}
    links = {element.text: element.attrs.get("href") for element in page.tagged("a")}
    expected_targets = {
        "标题链接": ("", "résumé"),
        "重复标题链接": ("", "résumé-1"),
        "已有标题链接": ("", "résumé"),
        "已有重复链接": ("", "résumé-1"),
        "含查询链接": ("display=wide", "résumé-1"),
        "同文件链接": ("display=wide", "résumé"),
    }
    for label, (query, identifier) in expected_targets.items():
        target = urlsplit(links[label])
        assert not target.scheme and not target.netloc and not target.path
        assert (target.query, unquote(target.fragment)) == (query, identifier)
        assert identifier in identifiers


def test_html_cli_prioritizes_source_heading_slugs_when_exported_ids_collide(
    tmp_path: Path,
) -> None:
    source = tmp_path / "标题冲突.md"
    source.write_text(
        "# Résumé\n\n## Resume\n\n"
        "[首个标题](#resume) [带重音目标](#résumé) [第二个标题](#resume-1)\n",
        encoding="utf-8",
    )
    output = tmp_path / "标题冲突.html"

    result = _run_html(source, "--out", str(output))

    assert result.returncode == 0, result.stderr
    page = _read_document(output)
    assert [element.attrs.get("id") for element in page.tagged("h1")] == ["résumé"]
    assert [
        element.attrs["id"] for element in page.tagged("h2") if element.attrs.get("id")
    ] == ["resume"]
    links = {element.text: element.attrs.get("href") for element in page.tagged("a")}
    assert {
        label: unquote(urlsplit(links[label]).fragment)
        for label in ("首个标题", "带重音目标", "第二个标题")
    } == {"首个标题": "résumé", "带重音目标": "résumé", "第二个标题": "resume"}


def test_html_cli_keeps_renamed_heading_links_on_the_selected_heading(
    tmp_path: Path,
) -> None:
    source = tmp_path / "manual.md"
    source.write_text(
        "# Manual\n\n## Check\n\n## Check\n\n## A B\n\n"
        "[chosen](#check-1) [other](#a-b)\n",
        encoding="utf-8",
    )

    rename = subprocess.run(
        [
            sys.executable, "-m", "doc_forge.cli", "rename-heading", source.name,
            "Check", "A&B", "--root", str(tmp_path), "--line", "5", "--apply",
        ],
        cwd=Path(__file__).resolve().parents[1],
        text=True,
        capture_output=True,
        check=False,
    )

    assert rename.returncode == 0, rename.stderr
    renamed = source.read_text(encoding="utf-8")
    assert "## A\\&B\n" in renamed
    assert "[chosen](#a-b) [other](#a-b-1)" in renamed
    output = tmp_path / "single.html"
    single = _run_html(source, "--out", str(output))
    assert single.returncode == 0, single.stderr
    bundle_dir = tmp_path / "bundle"
    bundle = _run_html(source, "--bundle", "--out", str(bundle_dir))
    assert bundle.returncode == 0, bundle.stderr

    for exported in (output, bundle_dir / "index.html", bundle_dir / "print.html"):
        page = _read_document(exported)
        headings = {
            element.text.removesuffix("#"): element.attrs["id"]
            for element in page.tagged("h2") if element.attrs.get("id")
        }
        links = {element.text: element.attrs.get("href") for element in page.tagged("a")}
        assert headings["A&B"] != headings["A B"]
        assert unquote(urlsplit(links["chosen"]).fragment) == headings["A&B"]
        assert unquote(urlsplit(links["other"]).fragment) == headings["A B"]


def test_html_cli_rewrites_source_heading_slugs_in_bundle_chapters_and_print(
    tmp_path: Path,
) -> None:
    first = tmp_path / "first chapter.md"
    second = tmp_path / "second chapter.md"
    first.write_text(
        "# Résumé\n\n"
        "[本篇标题](#resume) [本篇重复标题](#resume-1)\n\n"
        "[下篇标题](second%20chapter.md?layout=wide#resume) "
        "[下篇重复标题](second%20chapter.md#resume-1) "
        "[已有目标](second%20chapter.md#r%C3%A9sum%C3%A9-1)\n\n"
        "## Résumé\n",
        encoding="utf-8",
    )
    second.write_text(
        "# Résumé\n\n"
        "[次篇标题](#resume) [次篇重复标题](#resume-1) "
        "[返回首篇](first%20chapter.md#resume-1)\n\n"
        "## Résumé\n",
        encoding="utf-8",
    )
    output_dir = tmp_path / "手册包"

    result = _run_html(first, str(second), "--bundle", "--out", str(output_dir))

    assert result.returncode == 0, result.stderr
    expected_pages = {
        "first chapter.html": {
            "本篇标题": ("", "", "résumé"),
            "本篇重复标题": ("", "", "résumé-1"),
            "下篇标题": ("second chapter.html", "layout=wide", "résumé"),
            "下篇重复标题": ("second chapter.html", "", "résumé-1"),
            "已有目标": ("second chapter.html", "", "résumé-1"),
        },
        "second chapter.html": {
            "次篇标题": ("", "", "résumé"),
            "次篇重复标题": ("", "", "résumé-1"),
            "返回首篇": ("first chapter.html", "", "résumé-1"),
        },
        "print.html": {
            "本篇标题": ("", "", "résumé"),
            "本篇重复标题": ("", "", "résumé-1"),
            "下篇标题": ("", "", "résumé-2"),
            "下篇重复标题": ("", "", "résumé-3"),
            "已有目标": ("", "", "résumé-3"),
            "次篇标题": ("", "", "résumé-2"),
            "次篇重复标题": ("", "", "résumé-3"),
            "返回首篇": ("", "", "résumé-1"),
        },
    }
    pages = {name: _read_document(output_dir / name) for name in expected_pages}
    for name, expected_targets in expected_pages.items():
        page = pages[name]
        links = {element.text: element.attrs.get("href") for element in page.tagged("a")}
        identifiers = [
            element.attrs["id"] for element in page.elements if element.attrs.get("id")
        ]
        assert len(identifiers) == len(set(identifiers))
        for label, expected in expected_targets.items():
            target = urlsplit(links[label])
            assert not target.scheme and not target.netloc
            assert (unquote(target.path), target.query, unquote(target.fragment)) == expected
            destination = pages[unquote(target.path) or name]
            assert unquote(target.fragment) in {
                element.attrs["id"]
                for element in destination.elements if element.attrs.get("id")
            }


@pytest.mark.parametrize(
    ("toc_arguments", "show_toc"),
    [((), True), (("--no-toc",), False)],
    ids=["默认开启目录", "显式关闭目录"],
)
def test_html_cli_defaults_to_html_suffix_and_controls_toc(
    tmp_path: Path, toc_arguments: tuple[str, ...], show_toc: bool,
) -> None:
    source = tmp_path / "默认输出.md"
    source.write_text("# 默认输出\n\n无需手动指定输出文件。\n", encoding="utf-8")

    result = _run_html(source, *toc_arguments)

    assert result.returncode == 0, result.stderr
    page = _read_document(source.with_suffix(".html"))
    assert bool(page.tagged("nav")) is show_toc
    assert source.read_text(encoding="utf-8").startswith("# 默认输出")


@pytest.mark.parametrize(
    ("contents", "diagnostic"),
    [(None, "不存在"), (" \t\n", "不能为空")],
    ids=["缺失输入", "空白输入"],
)
def test_html_cli_rejects_missing_or_blank_input(
    tmp_path: Path, contents: str | None, diagnostic: str,
) -> None:
    source = tmp_path / "输入.md"
    output = tmp_path / "输出.html"
    if contents is not None:
        source.write_text(contents, encoding="utf-8")

    result = _run_html(source, "--out", str(output))

    assert result.returncode == 2
    assert diagnostic in result.stderr
    assert not output.exists()


def test_html_cli_merges_sources_in_order_with_unique_anchors_and_local_images(
    tmp_path: Path,
) -> None:
    labels = ("先读此篇", "再读此篇")
    sources = []
    images = []
    for directory_name, label in zip(("z-input", "a-input"), labels, strict=True):
        directory = tmp_path / directory_name
        directory.mkdir()
        source = directory / "手册.md"
        source.write_text(
            f"# 共同标题\n\n{label}\n\n![{label}插图](diagram.svg)\n",
            encoding="utf-8",
        )
        image = f'<svg xmlns="http://www.w3.org/2000/svg"><title>{label}</title></svg>'
        (directory / "diagram.svg").write_text(image, encoding="utf-8")
        sources.append(source)
        images.append(image.encode("utf-8"))
    output = tmp_path / "交付" / "合并.html"

    result = _run_html(sources[0], str(sources[1]), "--output", str(output))

    assert result.returncode == 0, result.stderr
    page = _read_document(output)
    assert tuple(element.text for element in page.tagged("p") if element.text in labels) == labels
    heading_ids = [element.attrs.get("id") for element in page.tagged("h1")]
    assert len(heading_ids) == 2 and all(heading_ids) and len(set(heading_ids)) == 2
    toc_targets = [
        unquote(urlsplit(element.attrs.get("href") or "").fragment)
        for element in page.tagged("a")
        if element.text == "共同标题"
    ]
    assert toc_targets == heading_ids
    for image, expected in zip(page.tagged("img"), images, strict=True):
        metadata, separator, payload = (image.attrs.get("src") or "").partition(",")
        assert separator and metadata.startswith("data:image/svg+xml")
        embedded = (
            base64.b64decode(payload, validate=True)
            if ";base64" in metadata
            else unquote_to_bytes(payload)
        )
        assert embedded == expected


def test_html_cli_requires_output_for_multiple_sources(tmp_path: Path) -> None:
    first = tmp_path / "第一篇.md"
    second = tmp_path / "第二篇.md"
    first.write_text("# 第一篇\n", encoding="utf-8")
    second.write_text("# 第二篇\n", encoding="utf-8")

    result = _run_html(first, str(second))

    assert result.returncode == 2
    assert "输出" in result.stderr
    assert set(tmp_path.iterdir()) == {first, second}


@pytest.mark.parametrize(
    ("second_contents", "output_is_second_input", "diagnostic"),
    [
        (None, False, "不存在"),
        ("# 第二篇\n\n![缺失图片](不存在.png)\n", False, "图片"),
        ("# 第二篇\n", True, "覆盖"),
    ],
    ids=["后续输入缺失", "后续输入缺图", "输出与后续输入同文件"],
)
def test_html_cli_preserves_existing_files_when_merge_fails(
    tmp_path: Path,
    second_contents: str | None,
    output_is_second_input: bool,
    diagnostic: str,
) -> None:
    first = tmp_path / "第一篇.md"
    first_contents = "# 第一篇\n"
    first.write_text(first_contents, encoding="utf-8")
    second = tmp_path / "第二篇.md"
    if second_contents is not None:
        second.write_text(second_contents, encoding="utf-8")
    output = tmp_path / "交付.html"
    if output_is_second_input:
        output.hardlink_to(second)
    else:
        output.write_text("<p>已有交付文件</p>\n", encoding="utf-8")
    existing_output = output.read_bytes()
    existing_files = set(tmp_path.iterdir())

    result = _run_html(first, str(second), "--out", str(output))

    assert result.returncode == 2
    assert diagnostic in result.stderr
    assert first.read_text(encoding="utf-8") == first_contents
    if second_contents is not None:
        assert second.read_text(encoding="utf-8") == second_contents
    assert output.read_bytes() == existing_output
    assert set(tmp_path.iterdir()) == existing_files


@pytest.mark.parametrize("failure", ["缺少图片", "覆盖源文件"])
def test_html_cli_reports_failures_without_damaging_source(tmp_path: Path, failure: str) -> None:
    source = tmp_path / "保留说明.md"
    content = "# 保留说明\n\n原稿应始终保留。\n"
    if failure == "缺少图片":
        content += "\n![缺失图片](不存在.png)\n"
    source.write_text(content, encoding="utf-8")
    output = source if failure == "覆盖源文件" else tmp_path / "未生成.html"

    result = _run_html(source, "--out", str(output))

    assert result.returncode == 2
    assert result.stderr.strip(), "失败时应在标准错误中说明原因"
    assert source.read_text(encoding="utf-8") == content
    if failure == "缺少图片":
        assert "图片" in result.stderr
        assert not output.exists()


def test_html_bundle_copies_encoded_images_without_basename_collisions(tmp_path: Path) -> None:
    source_dir = tmp_path / "原始资料"
    images = [source_dir / name / "路线 图.svg" for name in ("图片 一", "图片 二")]
    for index, image in enumerate(images, start=1):
        image.parent.mkdir(parents=True)
        image.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg"><title>插图 {index}</title></svg>',
            encoding="utf-8",
        )
    source = source_dir / "图文手册.md"
    image_urls = [quote(image.relative_to(source_dir).as_posix()) for image in images]
    source.write_text(
        f"# 中文图册\n\n![第一张]({image_urls[0]})\n\n"
        f"![第二张]({image_urls[1]})\n\n![重复第一张]({image_urls[0]})\n",
        encoding="utf-8",
    )
    source_bytes = source.read_bytes()
    image_bytes = [image.read_bytes() for image in images]
    output_dir = tmp_path / "交付目录"

    result = export_html_bundle(source, output_dir, title="中文 <图册>")

    assert result == output_dir / "index.html"
    assert source.read_bytes() == source_bytes
    assert [image.read_bytes() for image in images] == image_bytes
    assert {path.name for path in output_dir.iterdir()} == {"index.html", "print.html", "_images"}
    assert len(list((output_dir / "_images").iterdir())) == 2
    relocated = tmp_path / "迁移后的图册"
    output_dir.rename(relocated)
    source.unlink()
    for image in images:
        image.unlink()
    page = _read_document(relocated / "index.html")
    assert page.tagged("nav")
    assert [element.text for element in page.tagged("title")] == ["中文 <图册>"]
    assert [
        element.attrs.get("href") for element in page.tagged("a") if element.text == "打印整本手册"
    ] == ["print.html"]
    sources = [element.attrs.get("src") or "" for element in page.tagged("img")]
    assert len(sources) == 3 and sources[0] == sources[2] and sources[0] != sources[1]
    assert all(href.startswith("_images/") and not urlsplit(href).scheme for href in sources)
    assert [(relocated / unquote(href)).read_bytes() for href in sources] == [
        image_bytes[0], image_bytes[1], image_bytes[0],
    ]
    print_page = _read_document(relocated / "print.html")
    assert [element.attrs.get("src") for element in print_page.tagged("img")] == sources
    policy = next(
        element.attrs.get("content") or "" for element in page.tagged("meta")
        if element.attrs.get("http-equiv") == "Content-Security-Policy"
    )
    assert "img-src data: 'self'" in policy
    assert "script-src 'none'" in policy and "connect-src 'none'" in policy


def test_html_bundle_keeps_data_images_and_labels_remote_images(tmp_path: Path) -> None:
    source = tmp_path / "外部图片.md"
    image_url = "data:image/png;base64,iVBORw0KGgo="
    source.write_text(
        f"# 图片\n\n![内嵌]({image_url})\n\n![网络](https://example.org/image.png)\n",
        encoding="utf-8",
    )

    output = export_html_bundle(source, tmp_path / "图册", toc=False)

    page = _read_document(output)
    assert not page.tagged("nav")
    assert [image.attrs.get("src") for image in page.tagged("img")] == [image_url]
    assert not list((output.parent / "_images").iterdir())
    assert "外部图片，需联网查看" in page.tagged("body")[0].text
    assert not any(
        urlsplit(element.attrs.get("src") or "").scheme in {"http", "https"}
        for element in page.elements
    )


@pytest.mark.parametrize(
    ("markdown", "line"),
    [
        ("正文\n![缺图](missing.svg)\n", 2),
        ("第一行\n第二行\n![缺图](missing.svg)\n", 3),
        ("正文  \n![缺图](missing.svg)\n", 2),
        ("正文\\\n![缺图](missing.svg)\n", 2),
        ("正文\n![缺图][asset]\n\n[asset]: missing.svg\n", 2),
        ("正文\\\n![缺图][asset]\n\n[asset]: missing.svg\n", 2),
        ("`跨\n行代码` ![缺图](missing.svg)\n", 2),
        ("![跨\n行说明](existing.svg)\n![缺图](missing.svg)\n", 3),
        ("正文\n[![缺图](missing.svg)](https://example.org)\n", 2),
    ],
    ids=["软换行", "第三行", "空格硬换行", "反斜线硬换行", "引用式", "硬换行引用式", "多行代码", "多行说明", "链接内图片"],
)
def test_html_bundle_reports_actual_missing_image_reference_line(
    tmp_path: Path, markdown: str, line: int,
) -> None:
    source = tmp_path / "缺图说明.md"
    source.write_text(markdown, encoding="utf-8")
    image = tmp_path / "existing.svg"
    image.write_bytes(b"<svg/>")
    output_dir = tmp_path / "尚未生成" / "图册"

    with pytest.raises(ValueError) as diagnostic:
        export_html_bundle(source, output_dir)

    assert f"{source}:{line}:" in str(diagnostic.value)
    assert "missing.svg" in str(diagnostic.value)
    assert source.read_text(encoding="utf-8") == markdown
    assert image.read_bytes() == b"<svg/>"
    assert not output_dir.parent.exists()
    assert set(tmp_path.iterdir()) == {source, image}


@pytest.mark.parametrize(
    "destination", ["源文件", "源文件目录", "共同祖先目录", "图片文件", "图片目录"],
)
def test_html_bundle_rejects_source_or_image_overwrite_without_changes(
    tmp_path: Path, destination: str,
) -> None:
    source = tmp_path / "原稿" / "说明.md"
    source.parent.mkdir()
    image = tmp_path / "素材" / "示例.svg"
    image.parent.mkdir()
    image.write_bytes(b"<svg/>")
    source.write_text("# 保留原稿\n\n![示例](../素材/示例.svg)\n", encoding="utf-8")
    destinations = {
        "源文件": source,
        "源文件目录": source.parent,
        "共同祖先目录": tmp_path,
        "图片文件": image,
        "图片目录": image.parent,
    }
    original_files = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    original_paths = set(tmp_path.rglob("*"))

    with pytest.raises(ValueError):
        export_html_bundle(source, destinations[destination])

    assert {path: path.read_bytes() for path in original_files} == original_files
    assert set(tmp_path.rglob("*")) == original_paths


def test_html_bundle_refuses_nonempty_output_without_removing_user_files(tmp_path: Path) -> None:
    source = tmp_path / "原稿.md"
    source.write_text("# 保留现有交付\n", encoding="utf-8")
    output_dir = tmp_path / "已有图册"
    image_dir = output_dir / "_images"
    image_dir.mkdir(parents=True)
    existing = {
        output_dir / "index.html": b"original HTML",
        image_dir / "unused-user-image.svg": b"<svg/>",
        output_dir / "用户笔记.txt": "不能删除的个人笔记".encode(),
    }
    for path, contents in existing.items():
        path.write_bytes(contents)

    with pytest.raises(ValueError, match="输出目录必须为空"):
        export_html_bundle(source, output_dir)

    assert {path: path.read_bytes() for path in output_dir.rglob("*") if path.is_file()} == existing
    assert set(tmp_path.iterdir()) == {source, output_dir}


def test_html_bundle_accepts_empty_output_directory(tmp_path: Path) -> None:
    source = tmp_path / "原稿.md"
    source.write_text("# 可用空目录\n", encoding="utf-8")
    output_dir = tmp_path / "空目录"
    output_dir.mkdir()

    output = export_html_bundle(source, output_dir)

    assert output.is_file()
    assert {path.name for path in output_dir.iterdir()} == {"index.html", "print.html", "_images"}


@pytest.mark.parametrize("multiple_sources", [False, True], ids=["单篇", "多篇"])
@pytest.mark.parametrize("toc", [True, False], ids=["显示标题目录", "隐藏标题目录"])
def test_html_bundle_adds_whole_manual_print_page_and_navigation(
    tmp_path: Path, multiple_sources: bool, toc: bool,
) -> None:
    sources = []
    labels = ["准备", "恢复"] if multiple_sources else ["准备"]
    for label in labels:
        source = tmp_path / f"{label}.md"
        source.write_text(f"# {label}\n\n{label}正文。\n", encoding="utf-8")
        sources.append(source)

    output = export_html_bundle(sources, tmp_path / "手册包", toc=toc, title="值班手册")

    landing = _read_document(output)
    reading_pages = [landing]
    if multiple_sources:
        chapter_links = [element for element in landing.tagged("a") if element.text != "打印整本手册"]
        assert [element.text for element in chapter_links] == labels
        reading_pages.extend(
            _read_document(output.parent / unquote(element.attrs["href"]))
            for element in chapter_links
        )
    for page in reading_pages:
        assert [
            element.attrs.get("href") for element in page.tagged("a") if element.text == "打印整本手册"
        ] == ["print.html"]
    print_page = _read_document(output.parent / "print.html")
    assert [element.text for element in print_page.tagged("title")] == ["值班手册"]
    assert [
        element.text.removesuffix("#") for element in print_page.tagged("h1")
        if element.attrs.get("id")
    ] == labels
    chapters = print_page.tagged("section")
    assert [element.attrs.get("id") for element in chapters] == [
        f"document-{index}" for index in range(1, len(sources) + 1)
    ]
    assert all("manual-chapter" in (element.attrs.get("class") or "").split() for element in chapters)
    assert all(
        element.text.strip().endswith(f"{label}正文。")
        for element, label in zip(chapters, labels)
    )
    assert bool([
        element for element in print_page.tagged("nav") if element.attrs.get("aria-label") == "文档目录"
    ]) is toc
    assert [
        element.attrs.get("href") for element in print_page.tagged("a") if element.text == "返回手册"
    ] == ["index.html"]
    assert any(
        "manual-actions" in (element.attrs.get("class") or "").split() and "返回手册" in element.text
        for element in print_page.elements
    )
    styles = "".join(element.text for element in print_page.tagged("style"))
    print_styles = " ".join(styles.split("@media print {", 1)[1].split())
    assert ".heading-anchor, .manual-actions { display: none !important; }" in print_styles
    assert ".manual-chapter + .manual-chapter { break-before: page; }" in print_styles


def test_html_bundle_print_page_resolves_duplicate_headings_and_cross_document_links(
    tmp_path: Path,
) -> None:
    first = tmp_path / "前 言.md"
    second = tmp_path / "附录.md"
    first.write_text(
        "# 重复章节\n\n第一篇正文。\n\n"
        "[本篇详情](#详情) [本篇重复详情](#详情-1) [本文件](前%20言.md#详情)\n\n"
        "[下一篇](附录.md#详情) [下一篇整篇](附录.md)\n\n"
        "## 详情\n\n第一处详情。\n\n## 详情\n\n重复的详情。\n",
        encoding="utf-8",
    )
    second.write_text(
        "# 重复章节\n\n第二篇正文。\n\n"
        "[返回上一章](前%20言.md#详情-1) [当前详情](#详情) [上一篇整篇](前%20言.md)\n\n"
        "## 详情\n\n附录的详情。\n",
        encoding="utf-8",
    )

    output = export_html_bundle([second, first], tmp_path / "手册包")

    page = _read_document(output.parent / "print.html")
    chapters = page.tagged("section")
    assert len(chapters) == 2
    assert "第二篇正文。" in chapters[0].text and "第一篇正文。" not in chapters[0].text
    assert "第一篇正文。" in chapters[1].text and "第二篇正文。" not in chapters[1].text
    identifiers = [element.attrs["id"] for element in page.elements if element.attrs.get("id")]
    assert len(identifiers) == len(set(identifiers))
    details = [element.attrs["id"] for element in page.tagged("h2") if element.attrs.get("id")]
    assert len(details) == 3 and len(set(details)) == 3
    second_detail, first_detail, repeated_detail = details
    expected_targets = {
        "本篇详情": first_detail,
        "本篇重复详情": repeated_detail,
        "本文件": first_detail,
        "下一篇": second_detail,
        "下一篇整篇": chapters[0].attrs["id"],
        "返回上一章": repeated_detail,
        "当前详情": second_detail,
        "上一篇整篇": chapters[1].attrs["id"],
    }
    links = {element.text: element.attrs.get("href") for element in page.tagged("a")}
    for label, expected in expected_targets.items():
        target = urlsplit(links[label])
        assert not target.scheme and not target.netloc and not target.path
        assert unquote(target.fragment) == expected
        assert expected in identifiers
    assert all(
        unquote(target.fragment) in identifiers
        for element in page.tagged("a")
        if (target := urlsplit(element.attrs.get("href") or "")).fragment and not target.path
    )


@pytest.mark.parametrize("toc", [True, False], ids=["显示标题目录", "隐藏标题目录"])
def test_html_bundle_keeps_selected_document_order_links_and_images_after_moving(
    tmp_path: Path, toc: bool,
) -> None:
    first = tmp_path / "第一章" / "准备 阅读.md"
    second = tmp_path / "第二章" / "恢复.md"
    first.parent.mkdir()
    second.parent.mkdir()
    first_image = first.parent / "示例.svg"
    second_image = second.parent / "示例.svg"
    first_image.write_bytes(b"<svg>first</svg>")
    second_image.write_bytes(b"<svg>second</svg>")
    first.write_text(
        "# 准备\n\n![图一](示例.svg)\n\n"
        "[下一章](../第二章/恢复.md?mode=offline&view=full#恢复步骤)\n\n"
        "[本篇](准备%20阅读.md#准备) [当前页](#准备)\n",
        encoding="utf-8",
    )
    second.write_text(
        "# 恢复\n\n![图二](示例.svg)\n\n## 恢复步骤\n\n"
        "[返回](../第一章/准备%20阅读.md#准备)\n",
        encoding="utf-8",
    )
    output_dir = tmp_path / "离线包"

    result = export_html_bundle([second, first], output_dir, toc=toc, title="值班 <手册>")

    assert result == output_dir / "index.html"
    relocated = tmp_path / "已迁移"
    output_dir.rename(relocated)
    for source in [first, second, first_image, second_image]:
        source.unlink()
    landing = _read_document(relocated / "index.html")
    assert [element.text for element in landing.tagged("title")] == ["值班 <手册>"]
    assert [
        element.attrs.get("href") for element in landing.tagged("a") if element.text == "打印整本手册"
    ] == ["print.html"]
    links = [element for element in landing.tagged("a") if element.text != "打印整本手册"]
    assert [element.text for element in links] == ["恢复", "准备 阅读"]
    page_paths = [relocated / unquote(element.attrs["href"]) for element in links]
    assert {path.name for path in relocated.iterdir()} == {
        "index.html", "print.html", "恢复.html", "准备 阅读.html", "_images",
    }
    recovery, preparation = [_read_document(path) for path in page_paths]
    for page in [recovery, preparation]:
        assert [
            element.attrs.get("href") for element in page.tagged("a") if element.text == "打印整本手册"
        ] == ["print.html"]
        chapter_links = [element for element in page.tagged("a") if element.text != "打印整本手册"][:3]
        assert [element.text for element in chapter_links] == ["首页", "恢复", "准备 阅读"]
        assert [unquote(element.attrs["href"]) for element in chapter_links] == [
            "index.html", "恢复.html", "准备 阅读.html",
        ]
        assert [element.attrs.get("aria-label") for element in page.tagged("nav")] == (
            ["篇章导航", "文档目录"] if toc else ["篇章导航"]
        )
    preparation_links = {element.text: element.attrs.get("href") for element in preparation.tagged("a")}
    recovery_links = {element.text: element.attrs.get("href") for element in recovery.tagged("a")}
    next_target = urlsplit(preparation_links["下一章"])
    assert unquote(next_target.path) == "恢复.html"
    assert next_target.query == "mode=offline&view=full"
    assert unquote(next_target.fragment) == "恢复步骤"
    assert next_target.fragment and unquote(next_target.fragment) in {
        element.attrs.get("id") for element in recovery.elements
    }
    assert unquote(preparation_links["本篇"]) == "准备 阅读.html#准备"
    assert unquote(preparation_links["当前页"]) == "#准备"
    assert unquote(recovery_links["返回"]) == "准备 阅读.html#准备"
    image_paths = [
        relocated / unquote(page.tagged("img")[0].attrs["src"])
        for page in [preparation, recovery]
    ]
    assert image_paths[0] != image_paths[1]
    assert [path.read_bytes() for path in image_paths] == [b"<svg>first</svg>", b"<svg>second</svg>"]
    print_page = _read_document(relocated / "print.html")
    print_images = [element.attrs.get("src") or "" for element in print_page.tagged("img")]
    assert len(print_images) == 2
    assert all(href.startswith("_images/") and not urlsplit(href).scheme for href in print_images)
    assert [(relocated / unquote(href)).read_bytes() for href in print_images] == [
        b"<svg>second</svg>", b"<svg>first</svg>",
    ]


def test_html_bundle_assigns_case_insensitive_collision_safe_page_names(tmp_path: Path) -> None:
    source_names = [
        "index.md", "INDEX.MD", "index-2.md", "index.md",
        "print.md", "PRINT.MD", "print-2.md", "print.md",
    ]
    sources = []
    for index, name in enumerate(source_names):
        source = tmp_path / str(index) / name
        source.parent.mkdir()
        source.write_text(f"# 篇章 {index}\n", encoding="utf-8")
        sources.append(source)

    output = export_html_bundle(sources, tmp_path / "文档包")

    landing = _read_document(output)
    assert [
        element.attrs.get("href") for element in landing.tagged("a") if element.text == "打印整本手册"
    ] == ["print.html"]
    page_links = [element for element in landing.tagged("a") if element.text != "打印整本手册"]
    page_names = [unquote(link.attrs["href"]) for link in page_links]
    assert page_names == [
        "index-2.html", "INDEX-3.html", "index-2-2.html", "index-4.html",
        "print-2.html", "PRINT-3.html", "print-2-2.html", "print-4.html",
    ]
    assert len({name.casefold() for name in ["index.html", "print.html", *page_names]}) == 10
    for index, page_name in enumerate(page_names):
        page = _read_document(output.parent / page_name)
        assert page.tagged("h1")[0].text.startswith(f"篇章 {index}")


def test_html_bundle_sanitizes_page_stems_and_normalizes_unicode_collisions(
    tmp_path: Path,
) -> None:
    assert _portable_page_stem("CON") == "_CON"
    assert _portable_page_stem("a:b") == "a-b"
    assert _portable_page_stem("问题?") == "问题"
    assert _portable_page_stem("准备 阅读") == "准备 阅读"

    composed = tmp_path / "第一" / "é.md"
    decomposed = tmp_path / "第二" / "e\u0301.md"
    composed.parent.mkdir()
    decomposed.parent.mkdir()
    composed.write_text("# 组合字符\n", encoding="utf-8")
    decomposed.write_text("# 分解字符\n", encoding="utf-8")

    output = export_html_bundle([composed, decomposed], tmp_path / "文档包")

    landing = _read_document(output)
    assert [
        element.attrs.get("href") for element in landing.tagged("a") if element.text == "打印整本手册"
    ] == ["print.html"]
    page_names = [
        unquote(link.attrs["href"]) for link in landing.tagged("a") if link.text != "打印整本手册"
    ]
    assert page_names == ["é.html", "é-2.html"]
    assert (output.parent / page_names[0]).is_file()
    assert (output.parent / page_names[1]).is_file()


@pytest.mark.parametrize("multiple_sources", [False, True], ids=["单篇", "多篇"])
def test_html_bundle_warns_for_omitted_local_targets_without_following_links(
    tmp_path: Path, multiple_sources: bool,
) -> None:
    source = tmp_path / "入口.md"
    target = tmp_path / "未选中文档.md"
    attachment = tmp_path / "说明 文件.txt"
    source.write_text(
        "# 入口\n\n[未选中](未选中文档.md#准备) [重复](未选中文档.md#更多)\n\n"
        f"[附件]({quote(attachment.name)}) [重复附件]({quote(attachment.name)}?raw=1)\n\n"
        "[站外](https://example.org/elsewhere.md) [外部附件](https://example.org/说明.txt)\n",
        encoding="utf-8",
    )
    target_text = "![不应读取的缺图](missing.svg)\n\n[不应递归收集](间接链接.md)\n"
    target.write_text(target_text, encoding="utf-8")
    attachment.write_bytes(b"\xff\xfe")
    sources = [source]
    if multiple_sources:
        selected = tmp_path / "已选附录.md"
        selected.write_text("# 已选附录\n\n[同一遗漏文档](未选中文档.md)\n", encoding="utf-8")
        sources.append(selected)

    with pytest.warns(UserWarning, match="未包含以下本地链接目标（文档或附件）") as diagnostics:
        output = export_html_bundle(sources, tmp_path / "文档包")

    assert len(diagnostics) == 1
    diagnostic = str(diagnostics[0].message)
    assert diagnostic.count(str(target)) == 1
    assert diagnostic.count(str(attachment)) == 1
    assert "不递归" in diagnostic and "example.org" not in diagnostic
    assert "missing.svg" not in diagnostic and "间接链接.md" not in diagnostic
    expected_names = {"index.html", "print.html", "_images"}
    if multiple_sources:
        expected_names.update({"入口.html", "已选附录.html"})
    assert {path.name for path in output.parent.iterdir()} == expected_names
    source_page = output.parent / "入口.html" if multiple_sources else output
    page_links = {
        element.text: element.attrs.get("href") for element in _read_document(source_page).tagged("a")
    }
    assert unquote(page_links["未选中"]) == "未选中文档.md#准备"
    assert unquote(page_links["附件"]) == attachment.name
    assert target.read_text(encoding="utf-8") == target_text
    assert attachment.read_bytes() == b"\xff\xfe"


@pytest.mark.parametrize("existing_empty_output", [False, True], ids=["新目录", "空目录"])
def test_html_bundle_warning_as_error_does_not_publish_or_leave_staging(
    tmp_path: Path, existing_empty_output: bool,
) -> None:
    source = tmp_path / "原稿.md"
    source.write_text("# 原稿\n\n[未包含](未包含.md)\n", encoding="utf-8")
    output_dir = tmp_path / "文档包"
    if existing_empty_output:
        output_dir.mkdir()

    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        with pytest.raises(UserWarning, match="未包含以下本地链接目标"):
            export_html_bundle(source, output_dir)

    assert output_dir.exists() is existing_empty_output
    if output_dir.exists():
        assert not list(output_dir.iterdir())
    assert set(tmp_path.iterdir()) == {source} | ({output_dir} if existing_empty_output else set())


@pytest.mark.parametrize("invalid_sources", ["空列表", "重复", "目录", "非 Markdown"])
def test_html_bundle_rejects_invalid_explicit_source_lists(
    tmp_path: Path, invalid_sources: str,
) -> None:
    source = tmp_path / "原稿.md"
    source.write_text("# 原稿\n", encoding="utf-8")
    not_markdown = tmp_path / "说明.txt"
    not_markdown.write_text("# 不是 Markdown 文件\n", encoding="utf-8")
    choices = {
        "空列表": [],
        "重复": [source, source.parent / "." / source.name],
        "目录": [source, tmp_path],
        "非 Markdown": [source, not_markdown],
    }
    output_dir = tmp_path / "尚未生成" / "文档包"

    with pytest.raises(ValueError):
        export_html_bundle(choices[invalid_sources], output_dir)

    assert not output_dir.parent.exists()
    assert source.read_text(encoding="utf-8") == "# 原稿\n"


@pytest.mark.parametrize("existing_empty_output", [False, True], ids=["新目录", "空目录"])
@pytest.mark.parametrize("failure", ["图片写入", "发布"])
def test_html_bundle_cleans_staging_after_write_or_publication_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, existing_empty_output: bool, failure: str,
) -> None:
    source = tmp_path / "原稿.md"
    source.write_text("# 图片\n\n![图](image.svg)\n", encoding="utf-8")
    image = tmp_path / "image.svg"
    image.write_bytes(b"<svg/>")
    output_dir = tmp_path / "图册"
    if existing_empty_output:
        output_dir.mkdir()
    original_write_bytes = Path.write_bytes
    original_replace = Path.replace

    def fail_image_write(path: Path, contents: bytes) -> int:
        if path.parent.name == "_images":
            raise OSError("模拟图片写入失败")
        return original_write_bytes(path, contents)

    def fail_publication(path: Path, target: Path) -> Path:
        if path.name.startswith("doc-forge-html-bundle-"):
            raise OSError("模拟发布失败")
        return original_replace(path, target)

    if failure == "图片写入":
        monkeypatch.setattr(Path, "write_bytes", fail_image_write)
    else:
        monkeypatch.setattr(Path, "replace", fail_publication)

    with pytest.raises(ValueError, match="无法写入 HTML 文档包"):
        export_html_bundle(source, output_dir)

    assert source.read_text(encoding="utf-8") == "# 图片\n\n![图](image.svg)\n"
    assert image.read_bytes() == b"<svg/>"
    assert output_dir.exists() is existing_empty_output
    if output_dir.exists():
        assert not list(output_dir.iterdir())
    assert set(tmp_path.iterdir()) == {source, image} | ({output_dir} if existing_empty_output else set())
