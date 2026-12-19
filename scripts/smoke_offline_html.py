#!/usr/bin/env python3
"""使用已安装的 CLI 导出离线 HTML 示例，并从本地磁盘读取验证。"""

from __future__ import annotations

import os
import shlex
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_NAME = "离线交付指南.html"
SCREENSHOT_NAME = "离线阅读.png"
SCRIPT_EXAMPLE = "<script>window.__offlineHtmlSmokeExecuted = true;</script>"
EVENT_EXAMPLE = '<img src="https://example.com/unsafe.png" onerror="window.__offlineHtmlSmokeExecuted = true">'


def _find_chromium(playwright) -> Path | None:
    expected = Path(playwright.chromium.executable_path)
    browser_root = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "~/.cache/ms-playwright")).expanduser()

    expected_revision = next(
        (part.name.removeprefix("chromium-") for part in expected.parents if part.name.startswith("chromium-")),
        "",
    )
    headless_shell = browser_root / f"chromium_headless_shell-{expected_revision}" / "chrome-headless-shell-linux64/chrome-headless-shell"
    if headless_shell.is_file():
        return headless_shell

    if expected.is_file():
        return None

    candidates = sorted(
        candidate for pattern in (
            "chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell",
            "chromium-*/chrome-linux/chrome", "chromium-*/chrome-linux64/chrome",
        ) for candidate in browser_root.glob(pattern) if candidate.is_file()
    )
    if not candidates:
        raise RuntimeError(
            f"找不到 Playwright Chromium：期望路径 {expected}，浏览器缓存目录 {browser_root}。"
            "请使用已有 Playwright/Chromium 环境；此脚本不会下载浏览器。"
        )
    return candidates[-1]


def _check_browser(output: Path, safety_output: Path, screenshot: Path, playwright) -> None:
    from playwright.sync_api import expect

    requests: list[str] = []
    blocked_http: list[str] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    executable = _find_chromium(playwright)
    launch_options = {"headless": True}
    if executable is not None:
        launch_options["executable_path"] = str(executable)

    browser = playwright.chromium.launch(**launch_options)
    try:
        context = browser.new_context()
        context.set_offline(True)

        def block_http(route) -> None:
            scheme = urlsplit(route.request.url).scheme.lower()
            if scheme in {"http", "https"}:
                blocked_http.append(route.request.url)
                route.abort()
            else:
                route.continue_()

        context.route("**/*", block_http)
        page = context.new_page()
        page.set_default_timeout(10_000)
        page.on("request", lambda request: requests.append(request.url))
        page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
        page.on("pageerror", lambda error: page_errors.append(str(error)))

        page.goto(output.as_uri(), wait_until="load")
        expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
        assert page.evaluate("navigator.onLine") is False, "浏览器上下文没有断网"
        expect(page.locator("main h1")).to_contain_text("离线交付指南")
        expect(page.locator("main")).to_contain_text("接收者不需要安装工具")
        goals = page.locator("#交付目标 + ul")
        expect(goals.get_by_role("listitem").filter(has_text="只发送一个 HTML 文件")).to_be_visible()
        expect(goals.get_by_role("listitem").filter(has_text="把本地图片内嵌到 HTML 中")).to_be_visible()
        steps = page.locator("#操作步骤 + ol")
        expect(
            steps.get_by_role("listitem").filter(has_text="使用 doc-forge html 指定输入文档和输出文件。")
        ).to_be_visible()
        expect(
            steps.get_by_role("listitem").filter(has_text="只将验收通过的 HTML 文件发送给接收者。")
        ).to_be_visible()
        expect(page.locator("main pre code")).to_contain_text("doc-forge html")
        checklist = page.locator("#交付检查 + table")
        expect(checklist.get_by_role("columnheader", name="检查项", exact=True)).to_be_visible()
        expect(checklist.get_by_role("row").filter(has_text="本地图片")).to_contain_text(
            "离线交付流程图片完整显示"
        )
        expect(checklist.get_by_role("row").filter(has_text="外部链接")).to_contain_text(
            "显示中文联网提示，不自动访问"
        )
        print("PASS 中文内容、无序与有序列表、代码块和表格")

        image = page.locator("main img")
        expect(image).to_be_visible()
        expect(image).to_have_js_property("complete", True)
        assert image.evaluate("element => element.naturalWidth") > 0, "内嵌 SVG 图片没有成功解码"
        assert image.get_attribute("src").startswith("data:image/svg+xml;base64,"), "图片不是内嵌 data URI"
        print("PASS 输入图片已隔离，SVG data URI 仍可离线显示")

        page.get_by_role("link", name="交付检查", exact=True).first.click()
        expect(page.locator("#交付检查:target")).to_be_visible()
        print("PASS 中文页内链接跳转到可见目标")

        external_link = page.get_by_role("link", name="外部参考资料")
        expect(external_link).to_have_attribute("href", "https://example.com/help")
        expect(external_link).to_contain_text("外部链接")
        raw_html = page.locator("main").get_by_text(
            '<strong>这是原始 HTML 文本，不会作为 HTML 执行。</strong>', exact=True
        )
        expect(raw_html).to_be_visible()
        assert (
            page.locator("main strong").filter(
                has_text="这是原始 HTML 文本，不会作为 HTML 执行。"
            ).count()
            == 0
        ), "原始 HTML 输入被当成了活动元素"
        print("PASS 外链附联网提示，原始 HTML 仅作为文本显示")

        page.screenshot(path=screenshot, full_page=True)

        page.goto(safety_output.as_uri(), wait_until="load")
        expect(page.locator("main").get_by_text(SCRIPT_EXAMPLE, exact=True)).to_be_visible()
        expect(page.locator("main").get_by_text(EVENT_EXAMPLE, exact=True)).to_be_visible()
        assert page.evaluate("window.__offlineHtmlSmokeExecuted !== true"), "原始 HTML 脚本执行了"
        expect(page.locator("script, [onerror], [onload], a[href^='javascript:']")).to_have_count(0)
        expect(page.locator("main img")).to_have_count(0)
        external_image = page.get_by_role("link", name="外部示意图")
        expect(external_image).to_have_attribute("href", "https://example.com/offline-smoke.svg")
        expect(external_image).to_contain_text("外部图片，需联网查看")
        print("PASS 原始 script、事件属性与 javascript 链接不执行，外图仅保留联网提示")

        non_file_requests = [url for url in requests if urlsplit(url).scheme not in {"file", "data"}]
        if blocked_http or non_file_requests or console_errors or page_errors:
            raise AssertionError(
                "断网页面出现请求或运行错误："
                f"HTTP={blocked_http}, 非 file/data 请求={non_file_requests}, "
                f"console.error={console_errors}, pageerror={page_errors}"
            )
        print(f"PASS file:// 断网阅读：{len(requests)} 个本地请求，没有 HTTP 请求或页面错误")
    finally:
        browser.close()


def _validate_screenshot(screenshot: Path) -> tuple[int, int]:
    data = screenshot.read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise RuntimeError(f"离线阅读截图不是有效的 PNG 文件：{screenshot}")
    chunk_length = struct.unpack(">I", data[8:12])[0]
    if chunk_length != 13 or data[12:16] != b"IHDR":
        raise RuntimeError(f"离线阅读截图缺少有效的 PNG IHDR：{screenshot}")
    width, height = struct.unpack(">II", data[16:24])
    if width == 0 or height == 0:
        raise RuntimeError(f"离线阅读截图尺寸无效：{width}×{height}")
    return width, height


def _export(executable: str, source: Path, output: Path, option: str) -> None:
    original = source.read_bytes()
    command = [executable, "html", str(source), option, str(output)]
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
        raise RuntimeError(f"doc-forge html 失败，退出码 {result.returncode}。")
    if not output.is_file():
        raise FileNotFoundError(f"未生成 HTML 文件：{output}")
    if source.read_bytes() != original:
        raise AssertionError("导出过程改动了输入 Markdown。")


def main() -> int:
    root = Path(os.environ.get("TMPDIR", "/tmp")).expanduser().resolve() / "offline-html-smoke"
    fixtures = root / "fixtures"
    source_dir = fixtures / "offline_html"
    output_dir = root / "输出"
    output = output_dir / OUTPUT_NAME
    safety_output = output_dir / "安全校验.html"
    screenshot = root / SCREENSHOT_NAME

    if root.exists():
        shutil.rmtree(root)
    source_dir.mkdir(parents=True)
    output_dir.mkdir(parents=True)

    example_dir = ROOT / "examples" / "offline_html"
    source = source_dir / "离线交付指南.md"
    shutil.copy2(example_dir / "离线交付指南.md", source)
    shutil.copytree(example_dir / "assets", source_dir / "assets")
    safety_source = source_dir / "安全校验.md"
    safety_source.write_text(
        "# 原始 HTML 与外图安全校验\n\n"
        f"{SCRIPT_EXAMPLE}\n\n{EVENT_EXAMPLE}\n\n"
        "[危险脚本链接](javascript:window.__offlineHtmlSmokeExecuted=true)\n\n"
        "![外部示意图](https://example.com/offline-smoke.svg)\n",
        encoding="utf-8",
    )
    executable = shutil.which("doc-forge")
    if executable is None:
        raise RuntimeError("找不到 PATH 中已安装的 doc-forge 命令；请先安装项目后重试。")

    _export(executable, source, output, "--out")
    _export(executable, safety_source, safety_output, "-o")

    shutil.rmtree(source_dir)
    print(f"PASS 临时输入与图片已移除：{source_dir}")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise RuntimeError("需要已安装的 Playwright Python 包；此脚本不会安装额外依赖。") from error

    with sync_playwright() as playwright:
        _check_browser(output, safety_output, screenshot, playwright)

    width, height = _validate_screenshot(screenshot)

    print(f"离线 HTML：{output}")
    print(f"全页截图：{screenshot}")
    print(f"截图尺寸：{width}×{height} 像素")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
