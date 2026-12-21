from __future__ import annotations

import html
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

from doc_forge.offline_site import build_offline_site


SEARCH_QUERIES = ("离线检索短语", "请返回首页继续阅读", "print('本地代码')")


def _make_documents(root: Path) -> Path:
    source = root / "中文资料"
    (source / "docs" / "嵌套").mkdir(parents=True)
    (source / "assets").mkdir()
    (source / "index.md").write_text(
        "# 离线手册\n\n"
        "这是首页，参阅[部署指南](docs/嵌套/指南.md#关键步骤)。\n\n"
        "![本地流程图](assets/流程.svg)\n",
        encoding="utf-8",
    )
    (source / "docs" / "嵌套" / "指南.md").write_text(
        "# 部署指南\n\n## 关键步骤\n\n"
        "离线检索短语可以在没有网络时使用。\n\n"
        "```python\nprint('本地代码')\n```\n\n"
        "![嵌套目录中的图片](../../assets/流程.svg)\n\n"
        "请[返回首页](../../index.md#离线手册)**继续**阅读。\n",
        encoding="utf-8",
    )
    (source / "assets" / "流程.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20">'
        '<title>本地图片</title><circle cx="10" cy="10" r="8"/></svg>',
        encoding="utf-8",
    )
    return source


def _build(source: Path, output: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "site",
            "build",
            str(source),
            "--out",
            str(output),
            "--title",
            "离线手册示例",
        ],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def offline_site(tmp_path: Path) -> Path:
    source = _make_documents(tmp_path)
    output = tmp_path / "离线站点"
    result = _build(source, output)
    assert result.returncode == 0, result.stdout + result.stderr
    return output


def test_site_build_writes_local_pages_assets_and_search_index(offline_site: Path) -> None:
    index = offline_site / "index.html"
    guide = offline_site / "docs" / "嵌套" / "指南.html"
    assert index.is_file() and guide.is_file()

    home_html = index.read_text(encoding="utf-8")
    guide_html = guide.read_text(encoding="utf-8")
    assert 'lang="zh-CN"' in home_html
    assert "离线手册示例" in home_html
    assert "class=\"tree\"" in home_html and "文档目录" in home_html
    assert "codehilite" in guide_html and "本地代码" in guide_html
    assert (offline_site / "assets" / "流程.svg").is_file()

    links = [urlsplit(href) for href in re.findall(r'<a[^>]+href="([^"]+)"', home_html)]
    target = guide.resolve()
    assert any(
        (index.parent / unquote(link.path)).resolve() == target
        and unquote(link.fragment) == "关键步骤"
        for link in links
    )
    assert "assets/流程.svg" in guide_html or "assets/%E6%B5%81%E7%A8%8B.svg" in guide_html

    script = (offline_site / "_offline_site" / "search-index.js").read_text(encoding="utf-8")
    payload = re.search(r"window\.DOC_FORGE_SEARCH\s*=\s*(\{.*\});?\s*$", script, re.S)
    assert payload, script
    pages = json.loads(payload.group(1))["pages"]
    guide_entry = next(page for page in pages if page["title"] == "部署指南")
    section = next(item for item in guide_entry["sections"] if item["id"] == "关键步骤")
    for query in SEARCH_QUERIES:
        assert query in section["text"]
    assert guide_entry["path"].endswith("docs/%E5%B5%8C%E5%A5%97/%E6%8C%87%E5%8D%97.html")

    for path in offline_site.rglob("*"):
        if path.suffix.lower() in {".html", ".css", ".js"}:
            text = path.read_text(encoding="utf-8")
            assert "https://" not in text and "http://" not in text


def test_site_build_adds_whole_manual_print_page_to_all_reading_pages(offline_site: Path) -> None:
    print_page = offline_site / "print.html"
    markup = print_page.read_text(encoding="utf-8")
    assert 'class="manual-header"' in markup
    assert "离线手册示例" in markup
    assert "Ctrl+P" in markup and "Command+P" in markup
    assert markup.count('class="manual-chapter"') == 2
    assert markup.count("离线检索短语可以在没有网络时使用。") == 1
    assert markup.count("这是首页，参阅") == 1
    assert markup.index('id="document-1"') < markup.index('id="document-2"')
    assert 'id="document-1-部署指南"' in markup
    assert 'id="document-2-离线手册"' in markup
    assert "codehilite" in markup and "本地代码" in markup
    assert markup.count('src="assets/%E6%B5%81%E7%A8%8B.svg"') == 2
    assert ".manual-chapter + .manual-chapter { break-before: page; }" in markup
    assert 'href="index.html">返回手册</a>' in markup
    for reading_page in (offline_site / "index.html", offline_site / "docs" / "嵌套" / "指南.html"):
        page_markup = reading_page.read_text(encoding="utf-8")
        print_links = re.findall(r'<a href="([^"]+)">打印整本手册</a>', page_markup)
        assert len(print_links) == 1
        assert (reading_page.parent / print_links[0]).resolve() == print_page.resolve()


def test_site_print_namespaces_repeated_headings_and_preserves_document_order(tmp_path: Path) -> None:
    source = tmp_path / "文档源"
    (source / "子目录").mkdir(parents=True)
    first = source / "01-第一.md"
    first.write_text(
        "# 第一章\n\n## 相同标题\n\n"
        "[本章](#相同标题) [后章](子目录/README.md#相同标题) "
        "[HTML链接](子目录/README.html#相同标题) [目录链接](子目录/)\n\n"
        '<a id="原始锚点"></a><a name="旧锚点"></a>\n\n'
        "[原始链接](#原始锚点) [旧链接](#旧锚点)\n\n甲文唯一正文。\n",
        encoding="utf-8",
    )
    second = source / "子目录" / "README.md"
    second.write_text(
        "# 第二章\n\n## 相同标题\n\n"
        "[前章](../01-第一.md#相同标题)\n\n"
        '<a id="原始锚点"></a><a name="旧锚点"></a>\n\n乙文唯一正文。\n',
        encoding="utf-8",
    )
    originals = {path: path.read_bytes() for path in (first, second)}
    output = tmp_path / "阅读站"

    build_offline_site(source, output)

    markup = (output / "print.html").read_text(encoding="utf-8")
    assert markup.count('class="manual-chapter"') == 2
    assert "请选择左侧文档开始阅读" not in markup
    assert markup.count("甲文唯一正文。") == markup.count("乙文唯一正文。") == 1
    assert markup.index("甲文唯一正文。") < markup.index("乙文唯一正文。")
    identifiers = re.findall(r'\bid="([^"]+)"', markup)
    assert len(identifiers) == len(set(identifiers))
    assert {"document-1-相同标题", "document-2-相同标题"} <= set(identifiers)
    assert {"document-1-原始锚点", "document-2-原始锚点"} <= set(identifiers)
    assert 'name="document-1-旧锚点"' in markup and 'name="document-2-旧锚点"' in markup
    links = {
        html.unescape(text): unquote(href)
        for href, text in re.findall(r'<a href="([^"]+)">([^<]+)</a>', markup)
    }
    assert links["本章"] == links["前章"] == "#document-1-相同标题"
    assert links["后章"] == links["HTML链接"] == "#document-2-相同标题"
    assert links["目录链接"] == "#document-2"
    assert links["原始链接"] == "#document-1-原始锚点"
    assert links["旧链接"] == "#document-1-旧锚点"
    assert {path: path.read_bytes() for path in originals} == originals


def test_site_print_rebases_nested_markdown_and_raw_html_assets(tmp_path: Path) -> None:
    source = tmp_path / "中文资料"
    (source / "章节").mkdir(parents=True)
    (source / "assets").mkdir()
    (source / "附件").mkdir()
    resources = ("流程.svg", "响应式.svg", "内联.svg", "样式表.svg", "根目录.svg", "自闭合.svg")
    for name in resources:
        (source / "assets" / name).write_text(
            '<svg xmlns="http://www.w3.org/2000/svg"/>\n', encoding="utf-8"
        )
    attachment = source / "附件" / "操作说明.txt"
    attachment.write_text("本地附件\n", encoding="utf-8")
    (source / "章节" / "指南.md").write_text(
        "# 部署指南\n\n![本地图片](../assets/流程.svg)\n\n"
        "![根目录图片](/assets/根目录.svg)\n\n"
        "[本地附件](../附件/操作说明.txt?download=1#说明)\n\n"
        '<img src="../assets/流程.svg" srcset="../assets/流程.svg 1x, ../assets/响应式.svg 2x">\n'
        '<img src="/assets/根目录.svg" alt="原始HTML图片">\n'
        '<img src="../assets/自闭合.svg" />\n'
        '<div style="background-image: url(\'../assets/内联.svg\')">原始HTML正文 &amp; 实体</div>\n'
        '<style>.illustration { background-image: url("../assets/样式表.svg"); }</style>\n'
        '<label for="字段">名称</label><input id="字段" name="field">\n'
        '<span id="说明">字段说明</span><div aria-describedby="说明">示例</div>\n'
        '<a href="https://example.org/guide#section">外部链接</a>\n',
        encoding="utf-8",
    )
    output = tmp_path / "阅读站"

    build_offline_site(source, output)

    markup = html.unescape((output / "print.html").read_text(encoding="utf-8"))
    decoded = unquote(markup)
    assert markup.count('class="manual-chapter"') == 1
    assert 'src="assets/流程.svg"' in decoded
    assert 'src="assets/根目录.svg"' in decoded
    assert 'src="assets/自闭合.svg"' in decoded
    assert 'srcset="assets/流程.svg 1x, assets/响应式.svg 2x"' in decoded
    assert 'href="附件/操作说明.txt?download=1#说明"' in decoded
    assert "url('assets/内联.svg')" in decoded
    assert 'url("assets/样式表.svg")' in decoded
    assert "原始HTML正文 & 实体" in markup
    assert 'for="document-1-字段"' in markup and 'id="document-1-字段"' in markup
    assert 'name="field"' in markup
    assert 'aria-describedby="document-1-说明"' in markup
    assert 'href="https://example.org/guide#section"' in markup
    for name in resources:
        assert (output / "assets" / name).read_bytes() == (source / "assets" / name).read_bytes()
    assert (output / "附件" / "操作说明.txt").read_bytes() == attachment.read_bytes()


@pytest.fixture()
def styled_print_site(tmp_path: Path) -> Path:
    source = tmp_path / "带样式的文档"
    (source / "chapters").mkdir(parents=True)
    (source / "assets" / "css").mkdir(parents=True)
    (source / "assets" / "css" / "local.css").write_text(
        '#linked { color: rgb(12, 34, 56); background-image: url("../background.svg"); }\n'
        "@media screen { #linked { border-top: 3px solid #abc; } }\n",
        encoding="utf-8",
    )
    (source / "assets" / "background.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="2" height="2">'
        '<rect width="2" height="2" fill="green"/></svg>',
        encoding="utf-8",
    )
    for number, color in ((1, "red"), (2, "blue")):
        (source / "chapters" / f"0{number}-chapter.md").write_text(
            f"# 第 {number} 章\n\n"
            '<link rel="stylesheet" href="../assets/css/local.css" media="screen">\n'
            "<style>#badge { background-color: green; color: #abc; } "
            "@media screen { :is(#badge) { border-top: 2px solid #fff; } }</style>\n"
            '<div id="badge">内联 ID 样式</div><div id="linked">本地样式表</div>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" '
            'xmlns:xlink="http://www.w3.org/1999/xlink" width="40" height="40">'
            '<defs><linearGradient id="gradient">'
            f'<stop stop-color="{color}"/><stop offset="1" stop-color="{color}"/>'
            '</linearGradient><clipPath id="clip"><rect width="10" height="20"/></clipPath>'
            f'<path id="shape" d="M0 0h{number * 10}v10H0z"/></defs>'
            '<rect class="paint" width="20" height="20" fill="url(#gradient)" '
            'clip-path="url(#clip)"/>'
            '<use class="shape" xlink:href="#shape" y="20" fill="url(#gradient)"/>'
            '</svg>\n',
            encoding="utf-8",
        )
    originals = {path: path.read_bytes() for path in source.rglob("*") if path.is_file()}
    output = tmp_path / "带样式的站点"

    build_offline_site(source, output)

    assert all(path.read_bytes() == content for path, content in originals.items())
    return output


def test_site_print_preserves_svg_references_and_local_id_styles(styled_print_site: Path) -> None:
    markup = (styled_print_site / "print.html").read_text(encoding="utf-8")
    assert "style-src 'unsafe-inline';" in markup
    assert '<link rel="stylesheet"' not in markup
    assert markup.count('<style media="screen">') == 2
    assert "background-color: green; color: #abc;" in markup
    assert "border-top: 2px solid #fff;" in markup
    assert 'url("assets/background.svg")' in markup
    assert (styled_print_site / "assets" / "background.svg").is_file()
    assert (styled_print_site / "assets" / "css" / "local.css").is_file()
    for number in (1, 2):
        prefix = f"document-{number}"
        assert f'xlink:href="#{prefix}-shape"' in markup
        assert f'fill="url(#{prefix}-gradient)"' in markup
        assert f'clip-path="url(#{prefix}-clip)"' in markup
        assert f"#{prefix}-badge {{ background-color: green;" in markup
        assert f":is(#{prefix}-badge)" in markup
        assert f"#{prefix}-linked {{ color: rgb(12, 34, 56);" in markup


def test_site_print_inlines_recursive_css_imports_and_copies_relative_assets(
    tmp_path: Path,
) -> None:
    source = tmp_path / "带导入样式的文档"
    (source / "章节").mkdir(parents=True)
    (source / "assets" / "css" / "nested").mkdir(parents=True)
    (source / "assets" / "images").mkdir()
    (source / "章节" / "指南.md").write_text(
        '# 导入样式指南\n\n'
        '<link rel="stylesheet" href="../assets/css/root.css">\n'
        '<div id="imported">递归导入样式</div>\n',
        encoding="utf-8",
    )
    (source / "assets" / "css" / "root.css").write_text(
        '@import "nested/child.css" screen;\n'
        '@import url("cycle.css");\n'
        '#root { color: rgb(1, 2, 3); }\n',
        encoding="utf-8",
    )
    (source / "assets" / "css" / "nested" / "child.css").write_text(
        '@import url("../cycle.css") print;\n'
        '#imported { background-image: url("../../images/imported.svg"); }\n',
        encoding="utf-8",
    )
    (source / "assets" / "css" / "cycle.css").write_text(
        '@import "root.css";\n'
        '#cycle { background-image: url("../images/cycle.svg"); }\n',
        encoding="utf-8",
    )
    for name in ("imported.svg", "cycle.svg"):
        (source / "assets" / "images" / name).write_text(
            '<svg xmlns="http://www.w3.org/2000/svg"/>\n', encoding="utf-8"
        )

    output = tmp_path / "阅读站"
    build_offline_site(source, output)

    markup = (output / "print.html").read_text(encoding="utf-8")
    assert "@import" not in markup
    assert "@media screen" in markup and "@media print" in markup
    assert "url(\"assets/images/imported.svg\")" in markup
    assert "url(\"assets/images/cycle.svg\")" in markup
    for name in ("imported.svg", "cycle.svg"):
        assert (output / "assets" / "images" / name).is_file()


def test_file_url_print_renders_svg_and_local_styles(styled_print_site: Path) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as runner:
        browser = runner.chromium.launch(headless=True)
        context = browser.new_context(offline=True)
        network_requests: list[str] = []
        context.on(
            "request",
            lambda request: network_requests.append(request.url)
            if request.url.startswith(("http://", "https://"))
            else None,
        )
        page = context.new_page()
        page.goto((styled_print_site / "print.html").as_uri())
        for number in (1, 2):
            prefix = f"document-{number}"
            badge = page.locator(f"#{prefix}-badge")
            assert badge.evaluate("element => getComputedStyle(element).backgroundColor") == "rgb(0, 128, 0)"
            assert badge.evaluate("element => getComputedStyle(element).color") == "rgb(170, 187, 204)"
            assert badge.evaluate("element => getComputedStyle(element).borderTopColor") == "rgb(255, 255, 255)"
            linked = page.locator(f"#{prefix}-linked")
            assert linked.evaluate("element => getComputedStyle(element).color") == "rgb(12, 34, 56)"
            assert linked.evaluate("element => getComputedStyle(element).borderTopWidth") == "3px"
            assert "assets/background.svg" in linked.evaluate(
                "element => getComputedStyle(element).backgroundImage"
            )
            chapter = page.locator(f"#{prefix}")
            assert chapter.locator("use").evaluate("element => element.getBBox().width") == number * 10
            assert chapter.locator(".paint").get_attribute("fill") == f"url(#{prefix}-gradient)"
            assert chapter.locator(".paint").get_attribute("clip-path") == f"url(#{prefix}-clip)"
            assert page.locator(f"#{prefix}-gradient").count() == 1
            assert page.locator(f"#{prefix}-clip").count() == 1
        assert network_requests == []
        context.close()
        browser.close()


def test_file_url_search_reaches_section_and_loads_image(offline_site: Path) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as runner:
        try:
            browser = runner.chromium.launch(headless=True)
        except Exception as error:  # pragma: no cover - depends on CI browser cache
            pytest.skip(f"Chromium 不可用：{error}")
        context = browser.new_context(offline=True)
        network_requests: list[str] = []
        context.on(
            "request",
            lambda request: network_requests.append(request.url)
            if request.url.startswith(("http://", "https://"))
            else None,
        )
        page = context.new_page()
        page.goto((offline_site / "index.html").as_uri())
        page.locator("#site-search").fill("离线检索短语")
        result = page.locator("#search-results a.search-result").first
        assert result.is_visible()
        assert "离线检索短语" in result.locator(".search-result-excerpt").inner_text()
        assert "指南.html" in result.locator(".search-result-path").inner_text()
        result.click()
        assert page.locator("h2", has_text="关键步骤").is_visible()
        assert unquote(urlsplit(page.url).fragment) == "关键步骤"

        image = page.locator("main img").first
        assert image.is_visible()
        assert image.evaluate("img => img.complete && img.naturalWidth > 0")
        page.locator(".toc a", has_text="部署指南").click()
        assert unquote(urlsplit(page.url).fragment) == "部署指南"
        page.locator(".markdown-body h2 .heading-anchor").click()
        assert unquote(urlsplit(page.url).fragment) == "关键步骤"
        page.locator(".markdown-body a", has_text="返回首页").click()
        assert page.locator("h1", has_text="离线手册").is_visible()
        assert unquote(urlsplit(page.url).fragment) == "离线手册"
        page.set_viewport_size({"width": 390, "height": 844})
        menu = page.locator(".document-tree > summary")
        menu.click()
        assert not page.locator(".tree").is_visible()
        menu.click()
        assert page.locator(".tree").is_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.locator(".page-footer a", has_text="打印整本手册").click()
        assert Path(unquote(urlsplit(page.url).path)).name == "print.html"
        assert page.locator(".manual-chapter").count() == 2
        assert page.locator(".manual-chapter h1").all_text_contents() == ["部署指南#", "离线手册#"]
        assert page.locator(".manual-chapter img").evaluate_all(
            "images => images.every(image => image.complete && image.naturalWidth > 0)"
        )
        page.emulate_media(media="print")
        assert not page.locator(".manual-actions").first.is_visible()
        assert page.locator(".manual-chapter").nth(1).evaluate(
            "chapter => getComputedStyle(chapter).breakBefore"
        ) == "page"
        assert network_requests == []
        context.close()
        browser.close()


@pytest.mark.parametrize("query", SEARCH_QUERIES[1:])
def test_file_url_search_matches_inline_and_highlighted_code(offline_site: Path, query: str) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as runner:
        try:
            browser = runner.chromium.launch(headless=True)
        except Exception as error:  # pragma: no cover - depends on CI browser cache
            pytest.skip(f"Chromium 不可用：{error}")
        context = browser.new_context(offline=True)
        page = context.new_page()
        page.goto((offline_site / "index.html").as_uri())
        page.locator("#site-search").fill(query)
        result = page.locator("#search-results a.search-result").first
        assert result.is_visible(), query
        assert query in result.locator(".search-result-excerpt").inner_text()
        assert "指南.html" in result.locator(".search-result-path").inner_text()
        result.click()
        assert page.locator("h2", has_text="关键步骤").is_visible()
        assert unquote(urlsplit(page.url).fragment) == "关键步骤"
        context.close()
        browser.close()
