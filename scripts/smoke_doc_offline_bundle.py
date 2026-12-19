#!/usr/bin/env python3
"""通过正式 CLI 生成、打包并在断网 Chromium 中打开中文阅读站。"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from smoke_offline_html import _find_chromium


ROOT = Path(__file__).resolve().parents[1]
GUIDE = Path("指南/使用手册.md")
IMAGE = Path("图片/安装示意.svg")
SEARCH_TERM = "青色山脊云图"


def _make_fixture(source: Path) -> None:
    (source / GUIDE.parent).mkdir(parents=True)
    (source / IMAGE.parent).mkdir()
    (source / "index.md").write_text(
        f"# 离线交付示例\n\n请查看[安装说明]({GUIDE.as_posix()}#安装步骤)。\n",
        encoding="utf-8",
    )
    (source / GUIDE).write_text(
        "# 使用手册\n\n"
        "## 安装步骤\n\n"
        f"![安装示意图](../{IMAGE.as_posix()})\n\n"
        "## 校对流程\n\n"
        f"请在记录中查找{SEARCH_TERM}。\n",
        encoding="utf-8",
    )
    (source / IMAGE).write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="96" height="48">'
        '<rect width="96" height="48" fill="#315b83"/></svg>\n',
        encoding="utf-8",
    )


def _check_browser(site: Path) -> None:
    home = (site / "index.html").as_uri()
    guide = (site / GUIDE.with_suffix(".html")).as_uri()
    requests: list[str] = []
    failures: list[str] = []
    with sync_playwright() as playwright:
        executable = _find_chromium(playwright) or Path(playwright.chromium.executable_path)
        browser = playwright.chromium.launch(headless=True, executable_path=str(executable))
        try:
            page = browser.new_page(offline=True)
            page.on("request", lambda request: requests.append(request.url))
            page.on("requestfailed", lambda request: failures.append(f"{request.url}: {request.failure}"))
            page.on("pageerror", lambda error: failures.append(str(error)))
            page.on("console", lambda message: failures.append(message.text) if message.type == "error" else None)

            page.goto(home)
            assert not page.evaluate("navigator.onLine"), "Chromium 未断网"
            stylesheet = page.locator('link[rel="stylesheet"]')
            expect(stylesheet).to_have_count(1)
            assert stylesheet.evaluate("element => element.sheet !== null"), "本地样式未加载"
            page.locator("#site-search").fill(SEARCH_TERM)
            result = page.locator("#search-results a.search-result")
            expect(result).to_have_count(1)
            expect(result.locator(".search-result-excerpt mark")).to_have_text(SEARCH_TERM)
            result.click()
            expect(page).to_have_url(guide + "#" + quote("校对流程"))
            expect(page.locator("main h2#校对流程")).to_be_in_viewport()

            page.goto(home)
            page.locator("main").get_by_role("link", name="安装说明", exact=True).click()
            expect(page).to_have_url(guide + "#" + quote("安装步骤"))
            expect(page.locator("main h2#安装步骤")).to_be_in_viewport()
            image = page.locator("main").get_by_role("img", name="安装示意图")
            expect(image).to_be_visible()
            expect(image).to_have_js_property("currentSrc", (site / IMAGE).as_uri())
            expect(image).to_have_js_property("naturalWidth", 96)

            allowed_prefixes = (site.as_uri() + "/", "data:")
            outside = [url for url in requests if not url.startswith(allowed_prefixes)]
            assert not (outside or failures), f"站外请求：{outside}；浏览器错误：{failures}"
        finally:
            browser.close()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="doc-forge-offline-bundle-") as temporary:
        work = Path(temporary).resolve()
        source = work / "文档源"
        built = work / "生成站点"
        copied = work / "目录交付"
        archive = work / "阅读站.zip"
        extracted = work / "解压后 阅读站"
        _make_fixture(source)

        cli = [sys.executable, "-m", "doc_forge", "site"]
        subprocess.run([*cli, "build", str(source), "--out", str(built)], cwd=ROOT, check=True)
        shutil.rmtree(source)
        subprocess.run([*cli, "bundle", str(built), "--out", str(copied)], cwd=ROOT, check=True)
        subprocess.run([*cli, "bundle", str(built), "--out", str(archive)], cwd=ROOT, check=True)
        with ZipFile(archive) as bundle:
            bundle.extractall(extracted)
        for delivered in (copied, extracted):
            original = {path.relative_to(built): path.read_bytes() for path in built.rglob("*") if path.is_file()}
            packaged = {path.relative_to(delivered): path.read_bytes() for path in delivered.rglob("*") if path.is_file()}
            assert original == packaged, f"交付站点的文件或内容与原站点不一致：{delivered}"
        shutil.rmtree(built)
        for delivered in (copied, extracted):
            _check_browser(delivered)

    print("PASS 目录副本及解压 ZIP 均通过 file:// 离线验证中文搜索、标题链接和本地图片")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
