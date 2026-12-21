#!/usr/bin/env python3
"""Build and verify code-copy behavior in an offline HTML handbook bundle."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
import threading
import traceback
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from smoke_offline_html import _find_chromium


ROOT = Path(__file__).resolve().parents[1]
SOURCES = (ROOT / "examples/code_copy/index.md", ROOT / "examples/code_copy/代码示例.md")
EXPECTED_CODE = (
    'def assess_status(temperature, ready_count):\n'
    '    if temperature < 18 and ready_count > 0:\n'
    '        return "<需复核> & 已准备"\n'
    '\n'
    '    if ready_count == 0:\n'
    '        return "<暂停> & 等待补充"\n'
    '\n'
    '    return "温度 > 18"\n'
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _run_export(bundle: Path, evidence: Path, report: dict[str, object]) -> None:
    command = [
        sys.executable,
        "-m",
        "doc_forge",
        "html",
        *(str(source) for source in SOURCES),
        "--bundle",
        "--out",
        str(bundle),
    ]
    rendered = shlex.join(command)
    print(f"$ {rendered}", flush=True)
    completed = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    command_record = {
        "command": command,
        "cwd": str(ROOT),
        "exit_code": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }
    report["commands"].append(command_record)
    (evidence / "export.stdout.txt").write_text(completed.stdout, encoding="utf-8")
    (evidence / "export.stderr.txt").write_text(completed.stderr, encoding="utf-8")
    if completed.stdout:
        print(completed.stdout, end="" if completed.stdout.endswith("\n") else "\n", flush=True)
    if completed.stderr:
        print(completed.stderr, end="" if completed.stderr.endswith("\n") else "\n", file=sys.stderr, flush=True)
    require(completed.returncode == 0, f"导出命令失败，退出码 {completed.returncode}：{rendered}")
    require((bundle / "index.html").is_file(), "没有生成 index.html")
    require((bundle / "代码示例.html").is_file(), "没有生成代码示例章节页")
    require((bundle / "print.html").is_file(), "没有生成整本打印页")


def _check_browser(bundle: Path, evidence: Path, report: dict[str, object]) -> None:
    try:
        from playwright.sync_api import expect, sync_playwright
    except ImportError as error:
        raise RuntimeError(
            "需要已安装的 Playwright Python 包；此脚本不会安装依赖或下载浏览器。"
        ) from error

    browser_record: dict[str, object] = {
        "requests": [],
        "network_attempts": [],
        "console_errors": [],
        "page_errors": [],
        "checks": [],
        "screenshots": [],
    }
    report["browser"] = browser_record
    request_list = browser_record["requests"]
    network_attempts = browser_record["network_attempts"]
    console_errors = browser_record["console_errors"]
    page_errors = browser_record["page_errors"]
    screenshots = browser_record["screenshots"]

    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, _format: str, *_args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(bundle)))
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    server_url = f"http://127.0.0.1:{server.server_port}/index.html"
    browser_record["localhost_url"] = server_url

    with sync_playwright() as playwright:
        executable = _find_chromium(playwright)
        launch_options: dict[str, object] = {"headless": True}
        if executable is not None:
            launch_options["executable_path"] = str(executable)
            browser_record["executable"] = str(executable)
        else:
            browser_record["executable"] = str(playwright.chromium.executable_path)
        browser_record["browser_cache"] = os.environ.get(
            "PLAYWRIGHT_BROWSERS_PATH", "~/.cache/ms-playwright"
        )
        browser = playwright.chromium.launch(**launch_options)
        try:
            context = browser.new_context(
                viewport={"width": 1280, "height": 900},
                permissions=["clipboard-read", "clipboard-write"],
            )
            page = context.new_page()
            page.set_default_timeout(10_000)
            page.on("request", lambda request: request_list.append(request.url))
            page.on(
                "console",
                lambda message: console_errors.append(message.text)
                if message.type == "error"
                else None,
            )
            page.on("pageerror", lambda error: page_errors.append(str(error)))

            def screenshot(name: str) -> None:
                path = evidence / name
                page.screenshot(path=str(path), full_page=True)
                screenshots.append(str(path))

            page.goto(server_url, wait_until="load")
            expect(page.get_by_role("navigation", name="文档目录")).to_be_visible()
            chapter_link = page.get_by_role("link", name="代码示例", exact=True)
            expect(chapter_link).to_be_visible()
            chapter_link.click()
            expect(page.locator("article h1")).to_contain_text("代码示例")
            require(
                unquote(urlsplit(page.url).path).endswith("/代码示例.html"),
                "首页导航没有打开代码示例章节",
            )

            code = page.locator("main pre.codehilite code")
            require(code.count() == 1, "代码示例章节应包含一个代码块")
            actual_code = code.first.evaluate("element => element.textContent")
            require(actual_code == EXPECTED_CODE, f"导出的代码文本与输入不一致：{actual_code!r}")
            button = page.locator("button.copy-code")
            status = page.locator(".copy-code-status")
            require(button.count() == 1, "代码示例章节缺少复制按钮")
            require(status.count() == 1, "代码示例章节缺少复制状态")
            expect(button).to_have_text("复制")
            button.click()
            expect(status).to_have_text("已复制")
            clipboard = page.evaluate("navigator.clipboard.readText()")
            require(clipboard == EXPECTED_CODE, f"剪贴板文本与代码块不一致：{clipboard!r}")
            browser_record["checks"].append("localhost navigation and exact clipboard copy")
            screenshot("chapter-copy-success.png")
            print("PASS 章节导航与真实剪贴板复制：文本逐字匹配", flush=True)
            context.close()

            offline_context = browser.new_context(
                viewport={"width": 1280, "height": 900},
                offline=True,
            )

            def block_network(route) -> None:
                if urlsplit(route.request.url).scheme.lower() in {"http", "https", "ws", "wss"}:
                    network_attempts.append(route.request.url)
                    route.abort()
                else:
                    route.continue_()

            offline_context.route("**/*", block_network)
            offline_page = offline_context.new_page()
            offline_page.set_default_timeout(10_000)
            offline_page.on(
                "console",
                lambda message: console_errors.append(message.text)
                if message.type == "error"
                else None,
            )
            offline_page.on("pageerror", lambda error: page_errors.append(str(error)))

            def offline_screenshot(name: str) -> None:
                path = evidence / name
                offline_page.screenshot(path=str(path), full_page=True)
                screenshots.append(str(path))

            chapter_path = (bundle / "代码示例.html").as_uri()
            offline_page.goto(chapter_path, wait_until="load")
            require(offline_page.evaluate("navigator.onLine") is False, "file:// 页面没有处于断网状态")
            expect(offline_page.locator("article h1")).to_contain_text("代码示例")
            offline_code = offline_page.locator("main pre.codehilite code")
            require(offline_code.count() == 1, "离线章节没有显示代码块")
            require(
                offline_code.first.evaluate("element => element.textContent") == EXPECTED_CODE,
                "file:// 离线页面的代码内容与输入不一致",
            )
            browser_record["file_clipboard_api"] = offline_page.evaluate(
                """() => ({
                    secure_context: window.isSecureContext,
                    write_text_available: typeof navigator.clipboard?.writeText === "function",
                })"""
            )
            offline_page.locator("button.copy-code").click()
            expect(offline_page.locator(".copy-code-status")).to_have_text(
                "代码已选中，请手动复制"
            )
            selected = offline_page.evaluate("window.getSelection().toString()")
            require(selected == EXPECTED_CODE, f"降级选择文本不匹配：{selected!r}")
            browser_record["checks"].append("offline file fallback selects exact code text")
            offline_screenshot("file-copy-fallback.png")
            print("PASS file:// 断网降级：代码完整选中并显示手动复制提示", flush=True)

            offline_page.keyboard.press("ControlOrMeta+c")
            offline_page.evaluate(
                """() => {
                    const pasteTarget = document.createElement("textarea");
                    pasteTarget.setAttribute("aria-label", "手动复制验证");
                    document.querySelector("main").appendChild(pasteTarget);
                    pasteTarget.focus();
                }"""
            )
            offline_page.keyboard.press("ControlOrMeta+v")
            pasted = offline_page.get_by_role("textbox", name="手动复制验证").input_value()
            require(pasted == EXPECTED_CODE, f"手动复制粘贴文本不匹配：{pasted!r}")
            browser_record["manual_copy_text"] = pasted
            browser_record["checks"].append("offline file keyboard copy and paste preserve exact code text")
            offline_screenshot("file-manual-copy-paste.png")
            print("PASS file:// 真实键盘复制粘贴：缩进、空行和末尾换行逐字匹配", flush=True)

            offline_page.goto((bundle / "print.html").as_uri(), wait_until="load")
            require(offline_page.evaluate("navigator.onLine") is False, "打印页没有处于断网状态")
            expect(offline_page.locator(".manual-header h1")).to_have_text("离线代码复制手册")
            require(offline_page.locator("main pre.codehilite code").count() == 1, "打印页没有保留代码块")
            require(offline_page.locator("button.copy-code").count() == 0, "打印页不应包含复制按钮")
            require(offline_page.locator(".copy-code-status").count() == 0, "打印页不应包含复制状态")
            browser_record["checks"].append("print page contains code but no copy controls")
            offline_screenshot("print-page.png")
            print("PASS print.html 保留代码内容且不生成复制控件", flush=True)

            require(not network_attempts, f"离线页面尝试访问网络：{network_attempts}")
            require(not console_errors, f"浏览器 console.error：{console_errors}")
            require(not page_errors, f"浏览器页面异常：{page_errors}")
            offline_context.close()
        finally:
            browser.close()
            server.shutdown()
            server.server_close()
            server_thread.join(timeout=5)


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir())).expanduser().resolve()
    temporary_root.mkdir(parents=True, exist_ok=True)
    evidence = Path(tempfile.mkdtemp(prefix="doc-forge-offline-handbook-code-copy-", dir=temporary_root))
    bundle = evidence / "bundle"
    report: dict[str, object] = {
        "passed": False,
        "exit_code": 1,
        "evidence": str(evidence),
        "sources": [str(source) for source in SOURCES],
        "commands": [],
        "screenshots": [],
    }
    lines: list[str] = []
    error: BaseException | None = None
    try:
        for source in SOURCES:
            require(source.is_file(), f"缺少手册示例输入：{source}")
        _run_export(bundle, evidence, report)
        _check_browser(bundle, evidence, report)
        report["passed"] = True
        report["exit_code"] = 0
        lines.append("PASS offline handbook code-copy smoke")
        print(f"离线手册包：{bundle}")
        print(f"验收记录：{evidence / 'verification.log'}")
        return 0
    except BaseException as caught:
        error = caught
        report["error"] = str(caught)
        report["traceback"] = traceback.format_exc()
        lines.append(f"FAIL {caught}")
        print(f"FAIL {caught}", file=sys.stderr, flush=True)
        raise
    finally:
        (evidence / "verification.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
        (evidence / "verification.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    raise SystemExit(main())
