from __future__ import annotations

import base64
import subprocess
import sys
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import pytest
from markdown_it.token import Token

from doc_forge import html_export
from doc_forge.html_export import export_html


@dataclass
class _Element:
    tag: str
    attrs: dict[str, str | None]
    ancestors: tuple[_Element, ...]
    text: str = ""

    @property
    def inside_nav(self) -> bool:
        return any(ancestor.tag == "nav" for ancestor in self.ancestors)


class _Document(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[_Element] = []
        self.stack: list[_Element] = []
        self.errors: list[str] = []
        self.feed(markup)
        self.close()
        assert not self.errors, self.errors
        assert not self.stack, "导出的 HTML 标签必须完整闭合"

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        element = _Element(tag, dict(attrs), tuple(self.stack))
        self.elements.append(element)
        if tag not in {
            "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
            "meta", "param", "source", "track", "wbr",
        }:
            self.stack.append(element)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.elements.append(_Element(tag, dict(attrs), tuple(self.stack)))

    def handle_endtag(self, tag: str) -> None:
        if not self.stack or self.stack[-1].tag != tag:
            self.errors.append(f"不匹配的闭合标签：{tag}")
            return
        self.stack.pop()

    def handle_data(self, data: str) -> None:
        for element in self.stack:
            element.text += data

    def tagged(self, tag: str) -> list[_Element]:
        return [element for element in self.elements if element.tag == tag]

    def descendants(self, parent: _Element, tag: str) -> list[_Element]:
        return [
            element for element in self.tagged(tag)
            if any(ancestor is parent for ancestor in element.ancestors)
        ]


def _read_document(output: Path) -> _Document:
    return _Document(output.read_text(encoding="utf-8"))


def _headings(page: _Document) -> list[_Element]:
    return [
        element for element in page.elements
        if element.tag in {"h1", "h2", "h3", "h4", "h5", "h6"}
        and not element.inside_nav
    ]


def _navigation(page: _Document) -> _Element:
    navigation = page.tagged("nav")
    assert len(navigation) == 1, "开启目录时应只有一个静态导航区域"
    labelled_ids = (navigation[0].attrs.get("aria-labelledby") or "").split()
    labels = [
        next((element for element in page.elements if element.attrs.get("id") == ident), None)
        for ident in labelled_ids
    ]
    assert (navigation[0].attrs.get("aria-label") or "").strip() or (
        labels and all(element is not None and element.text.strip() for element in labels)
    ), "目录导航应有可访问名称"
    return navigation[0]


def _fragment(link: _Element) -> str:
    href = link.attrs.get("href") or ""
    target = urlsplit(href)
    assert not (target.scheme or target.netloc or target.path or target.query), href
    assert target.fragment, "目录应使用非空的原生页内片段链接"
    return unquote(target.fragment)


def _run_html(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "html", *arguments],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def test_html_toc_is_opt_in_and_explicit_false_preserves_default_output(tmp_path: Path) -> None:
    source = tmp_path / "默认阅读.md"
    source.write_text("# 默认阅读\n\n## 正文章节\n\n原稿不应改变。\n", encoding="utf-8")
    original = source.read_bytes()
    default = tmp_path / "default.html"
    disabled = tmp_path / "disabled.html"

    export_html(source, default)
    export_html(source, disabled, toc=False)

    assert default.read_bytes() == disabled.read_bytes()
    page = _read_document(default)
    assert not page.tagged("nav")
    assert len(_headings(page)) == 2
    assert source.read_bytes() == original


@pytest.mark.parametrize("output_option", ["--out", "-o", None])
def test_html_cli_toc_generates_native_navigation(
    tmp_path: Path, output_option: str | None,
) -> None:
    source = tmp_path / "命令行目录.md"
    source.write_text("# 命令行目录\n\n## 第一个章节\n\n## 第二个章节\n", encoding="utf-8")
    original = source.read_bytes()
    output = tmp_path / "交付" / "目录.html" if output_option else source.with_suffix(".html")
    arguments = [str(source), "--toc"]
    if output_option:
        arguments.extend([output_option, str(output)])

    result = _run_html(*arguments)

    assert result.returncode == 0, result.stderr
    page = _read_document(output)
    navigation = _navigation(page)
    assert [_fragment(link) for link in page.descendants(navigation, "a")] == [
        heading.attrs["id"] for heading in _headings(page)
    ]
    assert source.read_bytes() == original


def test_html_cli_help_documents_toc(tmp_path: Path) -> None:
    result = _run_html("--help")

    assert result.returncode == 0, result.stderr
    assert "--toc" in result.stdout
    assert "目录" in result.stdout
    assert not list(tmp_path.iterdir())


def test_html_cli_explicitly_disabling_toc_preserves_output(tmp_path: Path) -> None:
    source = tmp_path / "普通阅读.md"
    source.write_text("# 普通阅读\n\n## 正文章节\n", encoding="utf-8")

    result = _run_html(str(source), "--no-toc")

    assert result.returncode == 0, result.stderr
    assert not _read_document(source.with_suffix(".html")).tagged("nav")


def test_html_toc_uses_unique_chinese_and_collision_safe_heading_ids(tmp_path: Path) -> None:
    source = tmp_path / "重复标题.md"
    source.write_text(
        "# 重复标题验收\n\n## 重复中文标题\n\n## 重复中文标题\n\n"
        "### 后缀碰撞\n\n### 后缀碰撞\n\n### 后缀碰撞-1\n\n"
        "### !!!\n\n### ???\n\n## section\n\n## section-1\n",
        encoding="utf-8",
    )
    output = tmp_path / "重复标题.html"

    export_html(source, output, toc=True)

    page = _read_document(output)
    expected = [
        "重复标题验收", "重复中文标题", "重复中文标题-1", "后缀碰撞", "后缀碰撞-1",
        "后缀碰撞-1-1", "section", "section-1", "section-2", "section-1-1",
    ]
    assert [heading.attrs.get("id") for heading in _headings(page)] == expected
    assert [_fragment(link) for link in page.descendants(_navigation(page), "a")] == expected
    all_ids = [element.attrs["id"] for element in page.elements if element.attrs.get("id")]
    assert len(all_ids) == len(set(all_ids))
    self_links = [
        link for link in page.tagged("a")
        if "heading-anchor" in (link.attrs.get("class") or "").split()
    ]
    assert [_fragment(link) for link in self_links] == expected


def test_html_toc_reads_prepared_heading_token_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "预设标识.md"
    source.write_text("# 原始标题\n\n## 原始章节\n", encoding="utf-8")
    output = tmp_path / "预设标识.html"
    prepare_headings = html_export._set_headings

    def set_prepared_slugs(tokens: list[Token]) -> str:
        title = prepare_headings(tokens)
        heading_count = 0
        for index, token in enumerate(tokens):
            if token.type == "heading_open":
                ident = f"prepared-heading-{heading_count}"
                heading_count += 1
                token.meta["slug"] = ident
                tokens[index + 2].meta["slug"] = ident
        return title

    monkeypatch.setattr(html_export, "_set_headings", set_prepared_slugs)

    export_html(source, output, toc=True)

    page = _read_document(output)
    expected = ["prepared-heading-0", "prepared-heading-1"]
    assert [heading.attrs.get("id") for heading in _headings(page)] == expected
    assert [_fragment(link) for link in page.descendants(_navigation(page), "a")] == expected


@pytest.mark.parametrize(
    ("markdown", "levels", "labels"),
    [
        (
            "# 一级\n\n### 三级\n\n## 二级\n\n##### 五级\n\n## 二级末尾\n",
            [1, 3, 2, 5, 2],
            ["一级", "三级", "二级", "五级", "二级末尾"],
        ),
        (
            "### 从三级开始\n\n##### 五级\n\n# 回到一级\n\n###### 六级\n\n## 二级\n",
            [3, 5, 1, 6, 2],
            ["从三级开始", "五级", "回到一级", "六级", "二级"],
        ),
    ],
)
def test_html_toc_keeps_source_order_and_valid_lists_with_skipped_heading_levels(
    tmp_path: Path, markdown: str, levels: list[int], labels: list[str],
) -> None:
    source = tmp_path / "跳级标题.md"
    source.write_text(markdown, encoding="utf-8")
    output = tmp_path / "跳级标题.html"

    export_html(source, output, toc=True)

    page = _read_document(output)
    navigation = _navigation(page)
    links = page.descendants(navigation, "a")
    assert [link.text for link in links] == labels
    assert [int(heading.tag[1:]) for heading in _headings(page)] == levels
    assert [_fragment(link) for link in links] == [heading.attrs["id"] for heading in _headings(page)]
    list_items = page.descendants(navigation, "li")
    assert len(list_items) == len(labels)
    assert all(item.ancestors[-1].tag in {"ul", "ol"} for item in list_items)
    for listing in page.descendants(navigation, "ul") + page.descendants(navigation, "ol"):
        list_ancestors = [ancestor for ancestor in listing.ancestors if ancestor.tag in {"ul", "ol"}]
        if list_ancestors:
            assert listing.ancestors[-1].tag == "li", "子目录列表必须嵌套在列表项内"
    assert all(any(ancestor.tag == "li" for ancestor in link.ancestors) for link in links)


def test_html_toc_escapes_formatted_heading_text_without_nested_links(tmp_path: Path) -> None:
    source = tmp_path / "标题转义.md"
    source.write_text(
        '# **加粗** 与 `代码` &amp; <script>危险()</script>\n\n'
        '## [带链接的标题](relative.md) "引号" <b>不能执行</b>\n',
        encoding="utf-8",
    )
    output = tmp_path / "标题转义.html"

    export_html(source, output, toc=True)

    page = _read_document(output)
    links = page.descendants(_navigation(page), "a")
    assert [link.text for link in links] == [
        "加粗 与 代码 & <script>危险()</script>",
        '带链接的标题 "引号" <b>不能执行</b>',
    ]
    assert [_fragment(link) for link in links] == [heading.attrs["id"] for heading in _headings(page)]
    assert not page.tagged("script") and not page.tagged("b")
    assert all(not any(ancestor.tag == "a" for ancestor in link.ancestors) for link in page.tagged("a"))
    assert any(
        link.attrs.get("href") == "relative.md" and not link.inside_nav
        for link in page.tagged("a")
    )
    assert all(
        not attribute.lower().startswith("on")
        for element in page.elements for attribute in element.attrs
    )


@pytest.mark.parametrize("markdown", ["只有正文，没有标题。\n", "```markdown\n# 代码中的标题\n```\n"])
def test_html_toc_handles_documents_without_headings(tmp_path: Path, markdown: str) -> None:
    source = tmp_path / "无标题_阅读.md"
    source.write_text(markdown, encoding="utf-8")
    output = tmp_path / "无标题.html"

    export_html(source, output, toc=True)

    page = _read_document(output)
    assert not _headings(page)
    assert not page.tagged("nav"), "无标题文档不应生成空的导航区域"
    assert page.tagged("title")[0].text == "无标题 阅读"
    assert page.tagged("article")
    assert source.read_text(encoding="utf-8") == markdown


def test_html_toc_reuses_markdown_heading_parsing(tmp_path: Path) -> None:
    source = tmp_path / "标题语法.md"
    source.write_text(
        "一级标题\n========\n\n二级标题\n--------\n\n"
        "```markdown\n# 代码里的假标题\n```\n\n普通段落中的 # 不是标题。\n",
        encoding="utf-8",
    )
    output = tmp_path / "标题语法.html"

    export_html(source, output, toc=True)

    page = _read_document(output)
    links = page.descendants(_navigation(page), "a")
    assert [link.text for link in links] == ["一级标题", "二级标题"]
    assert [_fragment(link) for link in links] == [heading.attrs["id"] for heading in _headings(page)]
    assert any("代码里的假标题" in element.text for element in page.tagged("code"))


def test_html_toc_preserves_csp_embedded_images_and_existing_links(tmp_path: Path) -> None:
    source = tmp_path / "输入" / "离线目录.md"
    image = source.parent / "图片 空间" / "路线 图.png"
    image.parent.mkdir(parents=True)
    image_bytes = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
    )
    image.write_bytes(image_bytes)
    section_href = f"#{quote('图片章节')}"
    relative_href = "../guide.md#install"
    external_href = "https://example.org/guide?first=1&second=2"
    remote_image = "https://example.org/route.svg"
    source.write_text(
        "# 离线目录\n\n## 图片章节\n\n"
        f"![路线图]({quote(image.relative_to(source.parent).as_posix())})\n\n"
        f"[文内跳转]({section_href})\n\n[相对资料]({relative_href})\n\n"
        f"[外部资料]({external_href})\n\n![网络图]({remote_image})\n",
        encoding="utf-8",
    )
    original = source.read_bytes()
    disabled = tmp_path / "无目录" / "离线目录.html"
    enabled = tmp_path / "带目录" / "离线目录.html"

    export_html(source, disabled, toc=False)
    export_html(source, enabled, toc=True)

    plain = _read_document(disabled)
    page = _read_document(enabled)
    _navigation(page)
    policies = [
        [
            element.attrs.get("content") for element in document.tagged("meta")
            if (element.attrs.get("http-equiv") or "").lower() == "content-security-policy"
        ]
        for document in (plain, page)
    ]
    assert len(policies[0]) == 1 and policies[0] == policies[1]
    policy = policies[1][0] or ""
    assert all(directive in policy for directive in ("default-src 'none'", "script-src 'none'", "img-src data:"))
    assert not page.tagged("script")
    assert all(
        not attribute.lower().startswith("on")
        for element in page.elements for attribute in element.attrs
    )
    assert [image.attrs for image in plain.tagged("img")] == [image.attrs for image in page.tagged("img")]
    images = page.tagged("img")
    assert len(images) == 1 and images[0].attrs.get("alt") == "路线图"
    metadata, separator, payload = (images[0].attrs.get("src") or "").partition(",")
    assert separator and metadata == "data:image/png;base64"
    assert base64.b64decode(payload, validate=True) == image_bytes
    content_links = [link for link in page.tagged("a") if not link.inside_nav]
    assert [(link.attrs, link.text) for link in content_links] == [
        (link.attrs, link.text) for link in plain.tagged("a")
    ]
    assert {section_href, relative_href, external_href, remote_image} <= {
        link.attrs.get("href") for link in content_links
    }
    external = next(link for link in content_links if link.attrs.get("href") == external_href)
    assert {"noopener", "noreferrer"} <= set((external.attrs.get("rel") or "").split())
    assert "外部链接" in external.text
    assert source.read_bytes() == original
    assert image.read_bytes() == image_bytes
    assert list(enabled.parent.rglob("*")) == [enabled]
