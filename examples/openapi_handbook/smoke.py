#!/usr/bin/env python3
"""构建 JSON/YAML 手册并在离线浏览器中检查关键交互。"""

from __future__ import annotations

import shlex
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = Path(__file__).resolve().parent


class ResourceParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.resources: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "script" and values.get("src"):
            self.resources.append(values["src"] or "")
        elif tag == "link" and values.get("href"):
            rel = (values.get("rel") or "").lower().split()
            if any(value in rel for value in ("stylesheet", "icon", "preload", "modulepreload")):
                self.resources.append(values["href"] or "")
        elif tag in {"img", "source", "audio", "video"} and values.get("src"):
            self.resources.append(values["src"] or "")


def verify_local_resources(site: Path) -> None:
    for page in site.rglob("*.html"):
        parser = ResourceParser()
        parser.feed(page.read_text(encoding="utf-8"))
        for resource in parser.resources:
            parts = urlsplit(resource)
            if parts.scheme or parts.netloc:
                raise RuntimeError(f"外部页面资源不符合离线要求：{page.name} 引用了 {resource}")
            if not parts.path:
                continue
            target = (page.parent / unquote(parts.path)).resolve()
            if site.resolve() not in target.parents and target != site.resolve():
                raise RuntimeError(f"页面资源指向输出目录之外：{resource}")
            if not target.is_file():
                raise RuntimeError(f"页面引用的本地资源不存在：{target}")


def build_handbook(cli: str, source: Path, destination: Path) -> None:
    subprocess.run(
        [cli, "openapi-docs", str(source), "--out", str(destination)],
        cwd=ROOT,
        check=True,
    )
    index = destination / "index.html"
    if not index.is_file():
        raise RuntimeError(f"CLI 未生成手册首页：{index}")
    verify_local_resources(destination)
    pages = "\n".join(
        page.read_text(encoding="utf-8")
        for page in destination.rglob("*.html")
    )
    expected_content = (
        "/books",
        "查询书目",
        "200",
        "201",
        "400",
        "401",
        "404",
        "是",
        "bk-1042",
        "mb-238",
        "海边的房间",
        "publishedYear",
    )
    for expected in expected_content:
        if expected not in pages:
            raise RuntimeError(f"生成的手册中缺少输入规范内容：{expected}")


def exercise_offline_browser(site: Path) -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise RuntimeError(
            "浏览器检查需要 Playwright。请安装项目测试依赖并运行 `playwright install chromium`。"
        ) from error

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, args=["--allow-file-access-from-files"]
        )
        try:
            context = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
            context.set_offline(True)
            page = context.new_page()
            requests: list[str] = []
            page.on("request", lambda request: requests.append(request.url))
            search_page = site / "_docforge" / "search.html"
            if not search_page.is_file():
                raise RuntimeError(f"CLI 未生成离线搜索页面：{search_page}")
            page.goto(search_page.as_uri(), wait_until="load")

            search = page.locator("#handbook-search")
            search.wait_for(state="visible", timeout=5000)
            search.fill("/books")
            book_results = page.locator('#search-results a[href*="list-books"]')
            book_results.first.wait_for(state="visible", timeout=5000)
            search.fill("查看图书详情")
            detail_result = page.locator('#search-results a[href*="get-book"]')
            detail_result.first.wait_for(state="visible", timeout=5000)
            detail_result.first.click()

            curl_blocks = page.locator(".content pre")
            curl_block = None
            for candidate in curl_blocks.all():
                code_text = candidate.locator("code").inner_text().strip()
                if code_text.lower().startswith("curl "):
                    curl_block = candidate
                    break
            if curl_block is None:
                raise RuntimeError("图书详情页面中没有 curl 示例")
            curl_block.locator("button.copy-code").click()
            copied = page.evaluate("() => navigator.clipboard.readText()")
            if "curl" not in copied.lower() or "/books" not in copied:
                raise RuntimeError(f"剪贴板内容不是预期的 curl 示例：{copied!r}")
            if "Authorization: Bearer YOUR_TOKEN" not in shlex.split(copied):
                raise RuntimeError(f"curl 示例中的 bearer 认证参数不完整：{copied!r}")

            # 从响应中的 Book 链接跳转到 schema 页面并核对字段。
            schema_link = page.locator('a[href*="schemas/book.html"]')
            schema_link.first.wait_for(state="visible", timeout=5000)
            schema_link.first.click()
            page.get_by_text("publishedYear", exact=True).wait_for(state="visible", timeout=5000)

            unexpected = [url for url in requests if not url.startswith(("file:", "data:"))]
            if unexpected:
                raise RuntimeError(f"离线页面尝试请求非本地资源：{unexpected}")
            context.close()
        finally:
            browser.close()


def main() -> int:
    cli = shutil.which("doc-forge")
    if cli is None:
        raise RuntimeError(
            "未找到已安装的 doc-forge 命令，请先在仓库根目录运行 "
            "`python -m pip install -e .`。"
        )
    help_text = subprocess.run(
        [cli, "--help"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout
    if "openapi-docs" not in help_text:
        raise RuntimeError("当前安装的 doc-forge 未注册 openapi-docs 命令，请重新安装当前仓库。")

    with tempfile.TemporaryDirectory(prefix="doc-forge-openapi-smoke-", dir=ROOT) as temp_dir:
        base = Path(temp_dir)
        outputs = []
        for extension in ("json", "yaml"):
            source = EXAMPLE / f"openapi.{extension}"
            destination = base / f"handbook-{extension}"
            build_handbook(cli, source, destination)
            outputs.append(destination)
        exercise_offline_browser(outputs[0])

    print("OpenAPI 离线手册冒烟检查通过：JSON/YAML 构建、离线搜索、响应结构跳转和 curl 复制。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
