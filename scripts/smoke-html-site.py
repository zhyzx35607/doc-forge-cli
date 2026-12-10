#!/usr/bin/env python3
"""Export the example with the real CLI and check it in offline Chromium."""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def _check_in_browser(site: Path, screenshots: Path | None) -> None:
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
            page.set_default_timeout(5_000)
            page.on("request", lambda request: requests.append(request.url))
            page.on("requestfailed", lambda request: failures.append(f"{request.url}: {request.failure}"))
            page.on("pageerror", lambda error: page_errors.append(str(error)))

            home = site / "index.html"
            page.goto(home.as_uri())
            navigation = page.get_by_role("navigation", name="手册页面")
            navigation.get_by_role("link", name="发布离线站点").click()
            chapter = site / "章节" / "02-离线交付.html"
            expect(page).to_have_url(chapter.as_uri())
            expect(page.locator("main h1")).to_contain_text("发布离线站点")
            expect(navigation.get_by_role("link", name="发布离线站点")).to_have_attribute(
                "aria-current", "page"
            )
            image = page.locator("main img")
            expect(image).to_be_visible()
            expect(image).to_have_js_property("complete", True)
            assert image.evaluate("img => img.naturalWidth") > 0, "本地 SVG 未加载"
            print("PASS 浏览器目录导航与本地图片")
            if screenshots:
                page.screenshot(path=screenshots / "章节页面.png", full_page=True)

            page.goto(home.as_uri())
            page.locator("main").get_by_role("link", name="离线交付", exact=True).click(
                no_wait_after=True
            )
            expect(page.locator("main h2#检查生成结果:target")).to_contain_text("检查生成结果")
            print("PASS 文档链接与标题锚点跳转")
            if screenshots:
                page.screenshot(path=screenshots / "标题锚点.png", full_page=True)

            external = [url for url in requests if urlsplit(url).scheme != "file"]
            if external or failures or page_errors:
                raise AssertionError(
                    f"offline browser errors: network={external}, requestfailed={failures}, pageerror={page_errors}"
                )
            print(f"PASS 离线浏览：{len(requests)} 个 file:// 请求，无网络请求或页面错误")
        finally:
            browser.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("examples/site_export"), help="Markdown 示例目录")
    parser.add_argument("--site", type=Path, help="已有 html-site 输出目录；省略时先运行真实 CLI 导出")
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
            temporary = tempfile.TemporaryDirectory(prefix="doc-forge-html-site-")
            site = Path(temporary.name) / "site"
        source = args.source.resolve()
        subprocess.run(
            [sys.executable, "-m", "doc_forge.cli", "html-site", str(source), "--out", str(site)],
            check=True,
        )

    try:
        if not (site / "index.html").is_file():
            raise FileNotFoundError(f"生成站点首页不存在：{site / 'index.html'}")
        _check_in_browser(site, args.screenshots)
    finally:
        if temporary:
            temporary.cleanup()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
