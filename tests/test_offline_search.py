from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import unquote, urlsplit

import pytest

from doc_forge.offline_site import build_offline_site

if TYPE_CHECKING:
    from playwright.sync_api import Page


DOCUMENT_TITLE = "Orion 作业手册"
SECTION_TITLE = "操作记录"
DOCUMENT_PATH = Path("docs") / "嵌套" / "中文 #50%?&.html"
START_PATH = Path("reference") / "起点.html"
ENGLISH_PHRASE = "cobalt kestrel telemetry"
CHINESE_PHRASE = "青色山脊云图"


@pytest.fixture
def offline_search_site(tmp_path: Path) -> Path:
    source = tmp_path / "源文档"
    document = source / DOCUMENT_PATH.with_suffix(".md")
    document.parent.mkdir(parents=True)
    document.write_text(
        f"# {DOCUMENT_TITLE}\n\n## {SECTION_TITLE}\n\n"
        + "前置记录 " * 100
        + f"{ENGLISH_PHRASE} {CHINESE_PHRASE} "
        + "后续记录 " * 100,
        encoding="utf-8",
    )
    start = source / START_PATH.with_suffix(".md")
    start.parent.mkdir(parents=True)
    start.write_text("# 阅读起点\n\n在嵌套页面搜索全部文档。\n", encoding="utf-8")
    (source / "index.md").write_text("# 离线搜索手册\n", encoding="utf-8")
    output = tmp_path / "离线站点"
    build_offline_site(source, output)
    return output


@pytest.fixture
def offline_search_page(offline_search_site: Path) -> Iterator[Page]:
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as runner:
        try:
            browser = runner.chromium.launch(headless=True)
        except Exception as error:
            pytest.skip(f"Chromium 不可用：{error}")
        try:
            context = browser.new_context(offline=True)
            page = context.new_page()
            page.goto((offline_search_site / START_PATH).as_uri())
            assert page.evaluate("navigator.onLine") is False
            yield page
        finally:
            browser.close()


def test_file_search_shows_body_excerpt_when_first_term_only_matches_title(
    offline_search_page: Page,
) -> None:
    page = offline_search_page
    page.locator("#site-search").fill("Orion cobalt")
    results = page.locator("#search-results a.search-result")
    assert results.count() == 1
    result = results.first
    excerpt = result.locator(".search-result-excerpt")
    assert "cobalt" in excerpt.inner_text().lower()
    assert "cobalt" in [text.lower() for text in excerpt.locator("mark").all_inner_texts()]
    title = result.locator(".search-result-title").inner_text()
    assert DOCUMENT_TITLE in title
    assert SECTION_TITLE in title


def test_file_search_matches_body_and_recovers_from_missing_and_empty_queries(
    offline_search_page: Page,
) -> None:
    page = offline_search_page
    search = page.locator("#site-search")
    results = page.locator("#search-results a.search-result")
    empty = page.locator("#search-empty")
    status = page.locator("#search-status")

    for query, expected in (
        (ENGLISH_PHRASE.upper(), ENGLISH_PHRASE),
        (CHINESE_PHRASE, CHINESE_PHRASE),
    ):
        search.fill(query)
        assert results.count() == 1
        excerpt = results.first.locator(".search-result-excerpt")
        assert expected in excerpt.inner_text().lower()
        assert excerpt.locator("mark").count() > 0
        assert not empty.is_visible()

    search.fill("no-such-offline-search-token")
    assert results.count() == 0
    assert status.inner_text() == "没有找到匹配内容"
    assert empty.is_visible()

    for query in ("   ", ""):
        search.fill(query)
        assert results.count() == 0
        assert status.inner_text() == "输入关键词，搜索全部文档。"
        assert "关键词" in empty.inner_text()
        assert empty.is_visible()

    search.fill(CHINESE_PHRASE)
    assert results.count() == 1
    assert status.inner_text() == "找到 1 条结果"
    assert not empty.is_visible()


def test_file_search_navigates_from_nested_page_to_encoded_path_and_section(
    offline_search_site: Path, offline_search_page: Page
) -> None:
    page = offline_search_page
    page.locator("#site-search").fill(CHINESE_PHRASE)
    result = page.locator("#search-results a.search-result").first
    assert DOCUMENT_PATH.as_posix() in result.locator(".search-result-path").inner_text()
    result.click()

    location = urlsplit(page.url)
    assert location.scheme == "file"
    assert Path(unquote(location.path)) == offline_search_site / DOCUMENT_PATH
    assert unquote(location.fragment) == SECTION_TITLE
    assert page.locator("h2", has_text=SECTION_TITLE).is_visible()
    assert page.locator("#site-search").input_value() == ""
    assert not page.locator("#search-panel").is_visible()
