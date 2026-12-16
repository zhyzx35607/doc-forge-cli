#!/usr/bin/env python3
"""使用真实 CLI 和离线浏览器验证单篇 HTML 的可点击目录。"""

from __future__ import annotations

import base64
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
CHROMIUM = Path("/root/.cache/ms-playwright/chromium-1259/chrome-linux64/chrome")
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
)


def _export(source: Path, output: Path) -> None:
    executable = shutil.which("doc-forge")
    if executable is None:
        raise RuntimeError("找不到 PATH 中已安装的 doc-forge 命令；请先安装项目后重试。")
    command = [executable, "html", str(source), "--out", str(output), "--toc"]
    print(f"$ {shlex.join(command)}", flush=True)
    result = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    if result.returncode:
        raise RuntimeError(f"doc-forge html --toc 失败，退出码 {result.returncode}。")


def _browser_check(output: Path, screenshot: Path) -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise RuntimeError("需要已安装的 Playwright Python 包；此脚本不会安装额外依赖。") from error

    requests: list[str] = []
    blocked_http: list[str] = []
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as playwright:
        executable = CHROMIUM if CHROMIUM.is_file() else Path(playwright.chromium.executable_path)
        if not executable.is_file():
            raise RuntimeError(f"找不到可用 Chromium：{executable}")
        browser = playwright.chromium.launch(headless=True, executable_path=str(executable))
        try:
            context = browser.new_context()
            context.set_offline(True)

            def route_request(route) -> None:
                scheme = urlsplit(route.request.url).scheme.lower()
                if scheme in {"http", "https"}:
                    blocked_http.append(route.request.url)
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", route_request)
            page = context.new_page()
            page.set_default_timeout(10_000)
            page.on("request", lambda request: requests.append(request.url))
            page.on(
                "console",
                lambda message: console_errors.append(message.text)
                if message.type == "error"
                else None,
            )
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            page.goto(output.as_uri(), wait_until="load")

            assert page.evaluate("navigator.onLine") is False, "浏览器上下文没有断网"
            assert page.locator("nav").count() == 1, "--toc 应生成一个目录导航"
            toc_links = page.locator("nav a")
            headings = page.locator("article h1, article h2, article h3, article h4, article h5, article h6")
            assert toc_links.count() == headings.count() == 4, "目录必须覆盖全部四个标题"

            heading_ids = [headings.nth(index).get_attribute("id") for index in range(headings.count())]
            assert heading_ids == ["可点击目录验收", "重复章节", "重复章节-1", "图片章节"]
            fragments = [
                unquote(urlsplit(toc_links.nth(index).get_attribute("href") or "").fragment)
                for index in range(toc_links.count())
            ]
            assert fragments == heading_ids, "目录链接必须复用正文标题 ID"

            for index, ident in enumerate(heading_ids):
                toc_links.nth(index).click()
                assert page.evaluate("location.hash") == f"#{ident}", f"目录没有跳转到 {ident}"
                assert page.locator(f"#{ident}:target").count() == 1

            self_links = page.locator("a.heading-anchor")
            assert self_links.count() == headings.count(), "每个正文标题都应保留自链接"
            self_links.nth(2).click()
            assert page.evaluate("location.hash") == "#重复章节-1"
            assert page.locator("#重复章节-1:target").count() == 1
            print("PASS 中文重复标题的目录链接和标题自链接均可点击")

            main = page.locator("main")
            assert "正文内容必须完整保留。" in main.inner_text()
            assert "第二个重复章节仍然可定位。" in main.inner_text()
            image = page.get_by_alt_text("本地示意图")
            assert image.count() == 1
            assert (image.get_attribute("src") or "").startswith("data:image/png;base64,")
            assert image.evaluate("element => element.complete && element.naturalWidth > 0")
            print("PASS 正文内容和本地图片均完整保留并离线显示")

            page.screenshot(path=str(screenshot), full_page=True)
            non_local = [url for url in requests if urlsplit(url).scheme not in {"file", "data"}]
            if blocked_http or non_local or console_errors or page_errors:
                raise AssertionError(
                    "离线浏览出现网络请求或页面错误："
                    f"HTTP={blocked_http}, 非 file/data 请求={non_local}, "
                    f"console.error={console_errors}, pageerror={page_errors}"
                )
            print("PASS file:// 离线阅读没有 HTTP 请求、控制台错误或页面错误")
        finally:
            browser.close()


def main() -> int:
    tmp_base = Path(os.environ.get("TMPDIR", "/tmp")).expanduser().resolve()
    root = tmp_base / "toc-smoke"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)

    source = root / "目录验收.md"
    image = root / "本地图片.png"
    output = root / "目录验收.html"
    screenshot = root / "目录验收.png"
    image.write_bytes(PNG)
    source.write_text(
        "# 可点击目录验收\n\n"
        "正文内容必须完整保留。\n\n"
        "## 重复章节\n\n第一个重复章节。\n\n"
        "## 重复章节\n\n第二个重复章节仍然可定位。\n\n"
        "### 图片章节\n\n![本地示意图](本地图片.png)\n",
        encoding="utf-8",
    )
    original_source = source.read_bytes()
    original_image = image.read_bytes()

    _export(source, output)
    if not output.is_file():
        raise FileNotFoundError(f"未生成 HTML：{output}")
    assert source.read_bytes() == original_source, "导出过程修改了 Markdown 输入"
    assert image.read_bytes() == original_image, "导出过程修改了本地图片"
    _browser_check(output, screenshot)

    print(f"离线 HTML：{output}")
    print(f"全页截图：{screenshot}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
