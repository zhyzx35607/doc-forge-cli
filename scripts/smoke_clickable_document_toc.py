#!/usr/bin/env python3
"""使用真实 CLI 和离线浏览器验证单篇 HTML 的可点击目录。"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

from smoke_offline_html import _find_chromium, _validate_screenshot


ROOT = Path(__file__).resolve().parents[1]
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
)


def _export(source: Path, output: Path) -> list[str]:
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
    return command


def _browser_check(output: Path, screenshot: Path) -> dict:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise RuntimeError("需要已安装的 Playwright Python 包；此脚本不会安装额外依赖。") from error

    requests: list[str] = []
    blocked_http: list[str] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    jumps: list[dict] = []

    with sync_playwright() as playwright:
        executable = _find_chromium(playwright)
        launch_options = {"headless": True}
        if executable is not None:
            launch_options["executable_path"] = str(executable)
        browser = playwright.chromium.launch(**launch_options)
        try:
            context = browser.new_context(
                viewport={"width": 1200, "height": 900},
                permissions=["clipboard-read", "clipboard-write"],
            )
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
            heading_tags = headings.evaluate_all("elements => elements.map(element => element.tagName)")
            assert heading_tags == ["H1", "H2", "H2", "H3"], "标题层级或顺序被改变"
            fragments = [
                unquote(urlsplit(toc_links.nth(index).get_attribute("href") or "").fragment)
                for index in range(toc_links.count())
            ]
            assert fragments == heading_ids, "目录链接必须复用正文标题 ID"

            for index, ident in enumerate(heading_ids):
                toc_links.nth(index).click()
                fragment = page.evaluate("location.hash")
                assert unquote(fragment) == f"#{ident}", f"目录没有跳转到 {ident}"
                target = page.locator(f"#{ident}:target")
                assert target.count() == 1
                assert target.is_visible()
                jumps.append({"heading_id": ident, "location_hash": fragment, "target_visible": True})

            self_links = page.locator("a.heading-anchor")
            assert self_links.count() == headings.count(), "每个正文标题都应保留自链接"
            self_links.nth(2).click()
            assert unquote(page.evaluate("location.hash")) == "#重复章节-1"
            assert page.locator("#重复章节-1:target").count() == 1
            print("PASS 中文重复标题的目录链接和标题自链接均可点击")

            main = page.locator("main")
            assert "正文内容必须完整保留。" in main.inner_text()
            assert "第二个重复章节仍然可定位。" in main.inner_text()
            paragraphs = page.locator("article > p").all_text_contents()
            expected_paragraphs = [
                "正文内容必须完整保留。", "第一个重复章节。", "第二个重复章节仍然可定位。",
            ]
            assert paragraphs[:3] == expected_paragraphs, "正文段落的顺序被改变"
            image = page.get_by_alt_text("本地示意图")
            assert image.count() == 1
            assert (image.get_attribute("src") or "").startswith("data:image/png;base64,")
            assert image.evaluate("element => element.complete && element.naturalWidth > 0")
            diagram = page.get_by_alt_text("交付流程")
            assert (diagram.get_attribute("src") or "").startswith("data:image/svg+xml;base64,")
            assert diagram.evaluate("element => element.complete && element.naturalWidth > 0")
            print("PASS 正文内容和本地图片均完整保留并离线显示")

            page.get_by_role("link", name="返回首个重复章节", exact=True).click()
            assert unquote(page.evaluate("location.hash")) == "#重复章节"
            assert page.locator("#重复章节:target").count() == 1
            copied_url = self_links.nth(2).evaluate("element => element.href")
            assert unquote(urlsplit(copied_url).fragment) == "重复章节-1"
            page.evaluate("value => navigator.clipboard.writeText(value)", copied_url)
            clipboard_url = page.evaluate("navigator.clipboard.readText()")
            assert clipboard_url == copied_url, "浏览器剪贴板没有保存完整章节链接"
            page.goto(clipboard_url, wait_until="load")
            assert unquote(page.evaluate("location.hash")) == "#重复章节-1"
            assert page.locator("#重复章节-1:target").is_visible()
            assert page.locator("script, [onerror], [onload], link[rel='stylesheet']").count() == 0
            policy = page.locator("meta[http-equiv='Content-Security-Policy']").get_attribute("content")
            assert "script-src 'none'" in (policy or "")
            print("PASS 文内链接跳转、真实浏览器剪贴板复制与粘贴后重新打开章节链接")

            page.screenshot(path=str(screenshot), full_page=True)
            _validate_screenshot(screenshot)
            non_local = [url for url in requests if urlsplit(url).scheme not in {"file", "data"}]
            if blocked_http or non_local or console_errors or page_errors:
                raise AssertionError(
                    "离线浏览出现网络请求或页面错误："
                    f"HTTP={blocked_http}, 非 file/data 请求={non_local}, "
                    f"console.error={console_errors}, pageerror={page_errors}"
                )
            print("PASS file:// 离线阅读没有 HTTP 请求、控制台错误或页面错误")
            return {
                "offline": True,
                "heading_ids": heading_ids,
                "heading_tags": heading_tags,
                "paragraphs": paragraphs,
                "toc_jumps": jumps,
                "inline_link_target": "重复章节",
                "copied_heading_url": copied_url,
                "clipboard_url": clipboard_url,
                "reopened_target": "重复章节-1",
                "local_images_decoded": 2,
                "http_requests": blocked_http,
                "non_local_requests": non_local,
                "console_errors": console_errors,
                "page_errors": page_errors,
                "script_count": page.locator("script").count(),
                "content_security_policy": policy,
            }
        finally:
            browser.close()


def main() -> int:
    started_utc = datetime.now(timezone.utc).isoformat()
    tmp_base = Path(os.environ.get("TMPDIR", "/tmp")).expanduser().resolve()
    root = tmp_base / "toc-smoke"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)

    fixtures = root / "输入"
    fixtures.mkdir()
    source = fixtures / "目录验收.md"
    image = fixtures / "本地图片.png"
    diagram = fixtures / "交付流程.svg"
    output = root / "目录验收.html"
    screenshot = root / "目录验收.png"
    image.write_bytes(PNG)
    shutil.copy2(ROOT / "examples/offline_html/assets/交付流程.svg", diagram)
    source.write_text(
        "# 可点击目录验收\n\n"
        "正文内容必须完整保留。\n\n"
        "## 重复章节\n\n第一个重复章节。\n\n"
        "## 重复章节\n\n第二个重复章节仍然可定位。\n\n"
        "### 图片章节\n\n![本地示意图](本地图片.png)\n\n"
        "![交付流程](交付流程.svg)\n\n[返回首个重复章节](#重复章节)\n",
        encoding="utf-8",
    )
    original_source = source.read_bytes()
    original_image = image.read_bytes()
    original_diagram = diagram.read_bytes()

    command = _export(source, output)
    if not output.is_file():
        raise FileNotFoundError(f"未生成 HTML：{output}")
    assert source.read_bytes() == original_source, "导出过程修改了 Markdown 输入"
    assert image.read_bytes() == original_image, "导出过程修改了本地图片"
    assert diagram.read_bytes() == original_diagram, "导出过程修改了本地示意图"
    shutil.rmtree(fixtures)
    assert not fixtures.exists(), "未隔离 Markdown 与本地图片输入"
    evidence = _browser_check(output, screenshot)
    evidence.update(
        started_utc=started_utc,
        completed_utc=datetime.now(timezone.utc).isoformat(),
        head=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        working_tree_clean=not subprocess.check_output(
            ["git", "status", "--porcelain"], cwd=ROOT, text=True,
        ).strip(),
        verified_file_sha256={
            relative: hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()
            for relative in (
                "README.md", "doc_forge/cli.py", "doc_forge/html_export/__init__.py",
                "doc_forge/render.py", "doc_forge/heading_index.py", "scripts/smoke_cli.sh",
                "scripts/smoke_clickable_document_toc.py", "scripts/smoke_offline_html.py",
                "scripts/smoke_offline_html.sh",
                "tests/test_clickable_document_toc.py", "tests/test_html_export.py",
                ".github/workflows/ci.yml", "examples/offline_html/assets/交付流程.svg",
            )
        },
        cli_command=command,
        source_unchanged=True,
        input_images_unchanged=True,
        input_removed_before_browser=True,
        output_sha256=hashlib.sha256(output.read_bytes()).hexdigest(),
        screenshot_sha256=hashlib.sha256(screenshot.read_bytes()).hexdigest(),
        screenshot_dimensions=_validate_screenshot(screenshot),
    )
    evidence_path = root / "章节链接验证.json"
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"离线 HTML：{output}")
    print(f"全页截图：{screenshot}")
    print(f"跳转与剪贴板证据：{evidence_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
