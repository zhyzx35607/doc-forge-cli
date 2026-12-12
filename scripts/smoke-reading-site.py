#!/usr/bin/env python3
"""Build the Chinese reading-site example and exercise it from ``file://``."""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote, urlsplit

from playwright.sync_api import expect, sync_playwright


def _check_browser(site: Path, screenshots: Path | None) -> None:
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)

    requests: list[str] = []
    failures: list[str] = []
    page_errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            context = browser.new_context(offline=True)
            page = context.new_page()
            page.set_default_timeout(30_000)
            page.on("request", lambda request: requests.append(request.url))
            page.on("requestfailed", lambda request: failures.append(f"{request.url}: {request.failure}"))
            page.on("pageerror", lambda error: page_errors.append(str(error)))

            home = site / "index.html"
            page.goto(home.as_uri())
            assert not page.evaluate("navigator.onLine"), "浏览器未处于断网状态"
            expect(page.locator("html")).to_have_attribute("lang", "zh-CN")

            tree = page.get_by_role("navigation", name="文档目录")
            tree_links = tree.get_by_role("link")
            expect(tree_links).to_have_count(4)
            expect(tree.get_by_role("link", name="开始阅读", exact=True)).to_be_visible()
            tree.get_by_role("link", name="开始阅读", exact=True).click()
            guide = site / "指南" / "开始阅读.html"
            expect(page).to_have_url(guide.as_uri())
            expect(page.locator("main h1")).to_contain_text("开始阅读")
            expect(page.locator(".toc")).to_contain_text("文件树与标题导航")
            print("PASS 多文档文件树与页内导航")
            code = page.locator("main pre.codehilite code")
            expect(code).to_be_visible()
            assert "for document in documents:\n    print(document.as_posix())" in code.inner_text()
            print("PASS Python 代码块保留换行和缩进")

            # Follow a regular Markdown link across directories and into a heading.
            page.locator("main").get_by_role("link", name="更新资料", exact=True).click()
            update_page = site / "指南" / "维护" / "更新资料.html"
            expect(page).to_have_url(update_page.as_uri() + "#" + quote("更新资料"))
            expect(page.locator("main h2#更新资料")).to_be_in_viewport()
            page.get_by_role("navigation", name="页内导航").get_by_role(
                "link", name="资料校对", exact=True
            ).click()
            expect(page).to_have_url(update_page.as_uri() + "#" + quote("资料校对"))
            expect(page.locator("main h2#资料校对")).to_be_in_viewport()
            print("PASS 跨文档链接与标题锚点")
            if screenshots:
                page.screenshot(path=screenshots / "标题锚点.png", full_page=True)

            # Search from the home page, then prove the result resolves to the
            # indexed document and the exact section containing the Chinese term.
            page.goto(home.as_uri())
            search = page.locator("#site-search")
            search.fill("资料校对")
            result = page.locator("#search-results a.search-result").first
            expect(result).to_be_visible()
            expect(result.locator(".search-result-path")).to_contain_text("更新资料.html")
            expect(result.locator(".search-result-excerpt")).to_contain_text("资料校对需要同时检查内容与路径")
            if screenshots:
                page.screenshot(path=screenshots / "中文搜索.png", full_page=True)
            result.click()
            expect(page).to_have_url(update_page.as_uri() + "#" + quote("资料校对"))
            expect(page.locator("main h2#资料校对")).to_be_in_viewport()
            expect(page.locator("main")).to_contain_text("资料校对需要同时检查内容与路径")
            print("PASS 中文搜索结果指向真实文档与段落")

            # Traverse ../../ into another directory and load its ../assets image.
            page.locator("main").get_by_role("link", name="常见问题", exact=True).click()
            expect(page).to_have_url((site / "参考" / "常见问题.html").as_uri())
            image = page.locator("main img").first
            expect(image).to_be_visible()
            expect(image).to_have_js_property("complete", True)
            assert image.evaluate("img => img.naturalWidth") > 0, "子目录本地 SVG 未加载"
            print("PASS 多级文档相对链接与子目录图片")

            # A body-only query from two levels down must resolve back to the root.
            page.locator("main").get_by_role("link", name="更新资料", exact=True).click()
            expect(page).to_have_url(update_page.as_uri() + "#" + quote("资料校对"))
            search.fill("交付前检查三个动作")
            results = page.locator("#search-results a.search-result")
            expect(results).to_have_count(1)
            expect(results.locator(".search-result-excerpt mark")).to_have_text("交付前检查三个动作")
            results.click()
            expect(page).to_have_url(home.as_uri() + "#" + quote("离线交接"))
            expect(page.locator("main h2#离线交接")).to_be_in_viewport()
            expect(page.locator("main")).to_contain_text("交付前检查三个动作")
            print("PASS 深层页面中文正文搜索与跨目录段落跳转")

            page.goto(home.as_uri())
            image = page.locator("main img").first
            expect(image).to_be_visible()
            expect(image).to_have_js_property("complete", True)
            assert image.evaluate("img => img.naturalWidth") > 0, "本地 SVG 未加载"
            print("PASS 本地图片")
            if screenshots:
                page.screenshot(path=screenshots / "首页.png", full_page=True)

            page.set_viewport_size({"width": 390, "height": 844})
            menu = page.locator(".document-tree > summary")
            menu.click()
            expect(tree).to_be_hidden()
            menu.click()
            expect(tree).to_be_visible()
            search.fill("步骤是否连贯")
            expect(results).to_have_count(1)
            excerpt = results.locator(".search-result-excerpt")
            expect(excerpt).to_contain_text("步骤是否连贯、文件是否齐全")
            expect(excerpt.locator("mark")).to_have_text("步骤是否连贯")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            if screenshots:
                page.screenshot(path=screenshots / "移动端搜索.png")
            results.click()
            expect(page).to_have_url(guide.as_uri() + "#" + quote("中文关键词搜索"))
            expect(page.locator("main h2#中文关键词搜索")).to_be_in_viewport()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            if screenshots:
                page.screenshot(path=screenshots / "移动端正文.png")
            print("PASS 390×844 目录折叠与展开、正文搜索摘要高亮及段落跳转，页面无横向溢出")

            external = [url for url in requests if urlsplit(url).scheme not in {"", "file", "data"}]
            if external or failures or page_errors:
                raise AssertionError(
                    f"offline browser errors: network={external}, "
                    f"requestfailed={failures}, pageerror={page_errors}"
                )
            print(f"PASS file:// 断网浏览：{len(requests)} 个本地请求，无网络请求或页面错误")
        finally:
            browser.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("examples/reading_site"))
    parser.add_argument("--site", type=Path, help="已有阅读站输出目录")
    parser.add_argument("--out", type=Path, help="导出目录；省略时使用临时目录")
    parser.add_argument("--screenshots", type=Path, help="可选的浏览器截图目录")
    args = parser.parse_args()
    if args.site and args.out:
        parser.error("--site 与 --out 不能同时使用")

    temporary: tempfile.TemporaryDirectory[str] | None = None
    site = args.site.resolve() if args.site else None
    if site is None:
        if args.out:
            site = args.out.resolve()
        else:
            temporary = tempfile.TemporaryDirectory(prefix="doc-forge-reading-site-")
            site = Path(temporary.name) / "site"
        subprocess.run(
            [sys.executable, "-m", "doc_forge.cli", "site", str(args.source.resolve()), "--out", str(site)],
            check=True,
        )

    try:
        if not (site / "index.html").is_file():
            raise FileNotFoundError(f"生成站点首页不存在：{site / 'index.html'}")
        _check_browser(site, args.screenshots)
    finally:
        if temporary:
            temporary.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
