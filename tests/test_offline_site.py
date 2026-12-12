from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest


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
    indexed_text = re.sub(r"\s+", "", section["text"])
    for query in SEARCH_QUERIES:
        assert query in indexed_text
    assert guide_entry["path"].endswith("docs/%E5%B5%8C%E5%A5%97/%E6%8C%87%E5%8D%97.html")

    for path in offline_site.rglob("*"):
        if path.suffix.lower() in {".html", ".css", ".js"}:
            text = path.read_text(encoding="utf-8")
            assert "https://" not in text and "http://" not in text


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
