#!/usr/bin/env python3
"""Run a small real-CLI and Chromium smoke test for generated doc sites."""

from __future__ import annotations

import argparse
import functools
import subprocess
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format: str, *_args: object) -> None:
        pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def make_fixture(source: Path) -> None:
    (source / "guides").mkdir(parents=True)
    (source / "index.md").write_text(
        "# CI 恢复首页\n\n请查看[构建验证手册](guides/recovery.md#恢复流程)。\n",
        encoding="utf-8",
    )
    (source / "guides" / "recovery.md").write_text(
        "# CI 恢复手册\n\n"
        "## 恢复流程\n\n"
        "浏览器检索短语：amber kestrel telemetry。\n",
        encoding="utf-8",
    )


def build_site(source: Path, site: Path) -> str:
    command = [
        sys.executable,
        "-m",
        "doc_forge.cli",
        "site-export",
        str(source),
        "--out",
        str(site),
    ]
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    require(
        result.returncode == 0,
        "真实 CLI 站点构建失败：\n"
        f"命令：{' '.join(command)}\n{result.stdout}{result.stderr}",
    )
    for relative in (
        "index.html",
        "guides/recovery.html",
        "_docforge/site.css",
        "_docforge/search-index.js",
        "_docforge/search.js",
    ):
        require((site / relative).is_file(), f"CLI 未生成预期产物：{relative}")
    return f"命令：{' '.join(command)}\n退出码：{result.returncode}\n{result.stdout}{result.stderr}"


def exercise_browser(site: Path, artifacts: Path) -> str:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise RuntimeError("需要 Playwright Python 包；请安装项目 test extra。") from error

    handler = functools.partial(QuietHandler, directory=str(site.resolve()))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    screenshot = artifacts / "浏览器搜索结果.png"
    responses: list[tuple[str, int]] = []
    browser_errors: list[str] = []

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.on("response", lambda response: responses.append((response.url, response.status)))
                page.on(
                    "console",
                    lambda message: browser_errors.append(message.text)
                    if message.type == "error"
                    else None,
                )
                page.on("pageerror", lambda error: browser_errors.append(str(error)))

                nested_url = f"{base_url}/guides/recovery.html"
                response = page.goto(nested_url, wait_until="networkidle")
                require(response is not None and response.status == 200, "嵌套页面未返回 HTTP 200")
                require(
                    page.locator("body").get_attribute("data-site-root") == "..",
                    "嵌套页没有使用相对站点资源路径",
                )
                for path in (
                    "/_docforge/site.css",
                    "/_docforge/search-index.js",
                    "/_docforge/search.js",
                ):
                    statuses = [status for url, status in responses if urlsplit(url).path == path]
                    require(statuses and all(status == 200 for status in statuses), f"资源加载失败：{path}")

                search = page.locator("#site-search")
                search.fill("amber kestrel telemetry")
                result = page.locator("#search-results a.search-result").filter(
                    has_text="CI 恢复手册"
                )
                result.wait_for(state="visible", timeout=5000)
                snippet = result.locator("xpath=..").locator(".search-snippet")
                require("amber kestrel telemetry" in snippet.inner_text(), "搜索摘要未包含命中正文")
                result.click()
                page.wait_for_load_state("domcontentloaded")
                require(
                    urlsplit(page.url).path == "/guides/recovery.html"
                    and unquote(urlsplit(page.url).fragment) == "恢复流程",
                    f"搜索结果没有定位到正确段落：{page.url}",
                )
                require(
                    page.locator("#恢复流程").is_visible(),
                    "搜索结果的段落锚点未显示",
                )
                require(not any(status >= 500 for _, status in responses), "浏览器请求出现 HTTP 5xx")
                require(not browser_errors, "浏览器错误：" + "; ".join(browser_errors))
                page.screenshot(path=str(screenshot), full_page=True)
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    return (
        f"浏览器入口：{nested_url}（HTTP {response.status if response else '无响应'}）\n"
        f"搜索目标：/guides/recovery.html#恢复流程\n"
        f"截图：{screenshot}\n"
        f"请求：{responses}\n"
        f"浏览器错误：{browser_errors}\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--artifacts",
        type=Path,
        help="产物目录；默认在系统临时目录中新建并保留一个目录",
    )
    args = parser.parse_args()

    artifacts = args.artifacts or Path(
        tempfile.mkdtemp(prefix="doc-forge-site-ci-recovery-")
    )
    artifacts = artifacts.resolve()
    artifacts.mkdir(parents=True, exist_ok=True)
    source = artifacts / "source"
    site = artifacts / "site"
    source.mkdir(parents=True, exist_ok=True)
    make_fixture(source)

    cli_record = build_site(source, site)
    browser_record = exercise_browser(site, artifacts)
    log = f"CLI 记录：\n{cli_record}\n浏览器记录：\n{browser_record}"
    (artifacts / "verification.log").write_text(log, encoding="utf-8")
    print("CLI + Chromium 站点冒烟通过")
    print(f"站点产物：{site}")
    print(f"截图：{artifacts / '浏览器搜索结果.png'}")
    print(f"验证日志：{artifacts / 'verification.log'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
