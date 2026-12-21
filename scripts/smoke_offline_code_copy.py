#!/usr/bin/env python3
"""Build and install the current wheel, then verify site code-copy buttons in Chromium."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from smoke_offline_html import _find_chromium


ROOT = Path(__file__).resolve().parents[1]
CODE_BLOCKS = (
    'def greet(name):\n    return f"你好，{name}！"\n\nprint(greet("离线读者"))\n',
    "printf '%s\\n' 'copy stays offline'\n",
    "line one\nline two with 雪\n",
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _make_source(source: Path) -> None:
    source.mkdir(parents=True)
    markdown = [
        "# 离线代码复制验收",
        "",
        "逐个点击下面三个代码块的复制按钮，并检查剪贴板内容。",
        "",
        "## Python 示例",
        "",
        "```python",
        CODE_BLOCKS[0].rstrip("\n"),
        "```",
        "",
        "## Shell 示例",
        "",
        "```bash",
        CODE_BLOCKS[1].rstrip("\n"),
        "```",
        "",
        "## 纯文本示例",
        "",
        "```text",
        CODE_BLOCKS[2].rstrip("\n"),
        "```",
        "",
    ]
    (source / "index.md").write_text("\n".join(markdown), encoding="utf-8")
    (source / "doc-forge.toml").write_text('title = "离线代码复制验收"\n', encoding="utf-8")


def _check_browser(site: Path, evidence: Path, report: dict[str, object]) -> None:
    try:
        from playwright.sync_api import expect, sync_playwright
    except ImportError as error:
        raise RuntimeError(
            "需要已安装的 Playwright Python 包；此脚本不会安装依赖或下载浏览器。"
        ) from error

    browser_record: dict[str, object] = {
        "requests": [],
        "request_failures": [],
        "blocked_http": [],
        "console_errors": [],
        "page_errors": [],
        "copies": [],
        "screenshots": [],
    }
    report["browser"] = browser_record
    server_log: list[str] = []

    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            server_log.append(format % args)

    handler = partial(QuietHandler, directory=str(site))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    server_url = f"http://127.0.0.1:{server.server_port}/index.html"
    browser_record["localhost_url"] = server_url

    with sync_playwright() as playwright:
        executable = _find_chromium(playwright)
        executable = executable or Path(playwright.chromium.executable_path)
        require(executable.is_file(), f"找不到已安装的 Chromium：{executable}")
        browser_record["executable"] = str(executable)
        browser_record["browser_cache"] = os.environ.get(
            "PLAYWRIGHT_BROWSERS_PATH", "~/.cache/ms-playwright"
        )
        browser = playwright.chromium.launch(headless=True, executable_path=str(executable))
        context = browser.new_context(
            viewport={"width": 1280, "height": 900},
            permissions=["clipboard-read", "clipboard-write"],
        )
        page = context.new_page()
        page.set_default_timeout(10_000)
        page.on("request", lambda request: browser_record["requests"].append(request.url))
        page.on(
            "requestfailed",
            lambda request: browser_record["request_failures"].append(
                {"url": request.url, "failure": request.failure}
            ),
        )
        page.on(
            "console",
            lambda message: browser_record["console_errors"].append(message.text)
            if message.type == "error"
            else None,
        )
        page.on("pageerror", lambda error: browser_record["page_errors"].append(str(error)))

        def take_screenshot(name: str) -> None:
            path = evidence / name
            page.screenshot(path=str(path), full_page=True)
            browser_record["screenshots"].append(str(path))
            report["screenshots"] = list(browser_record["screenshots"])

        try:
            page.goto(server_url, wait_until="load")
            require(page.evaluate("window.isSecureContext"), "localhost 页面不是安全上下文")
            expect(page.locator("main h1")).to_contain_text("离线代码复制验收")
            buttons = page.get_by_role("button", name="复制代码", exact=True)
            require(buttons.count() == len(CODE_BLOCKS), "复制按钮数量与代码块数量不一致")
            statuses = page.locator(".copy-code-status")
            require(statuses.count() == len(CODE_BLOCKS), "复制状态数量与代码块数量不一致")
            code_blocks = page.locator(".markdown-body pre.codehilite code")
            require(code_blocks.count() == len(CODE_BLOCKS), "页面代码块数量不符合验收输入")

            for index, expected in enumerate(CODE_BLOCKS):
                code = code_blocks.nth(index)
                actual_code = code.evaluate("element => element.textContent")
                require(
                    actual_code == expected,
                    f"第 {index + 1} 个代码块文本与 Markdown 输入不一致：{actual_code!r}",
                )
                button = buttons.nth(index)
                button.click()
                status = statuses.nth(index)
                expect(status).to_have_text("已复制")
                clipboard = page.evaluate("navigator.clipboard.readText()")
                require(
                    clipboard == expected,
                    f"第 {index + 1} 个复制按钮写入的剪贴板文本不匹配：{clipboard!r}",
                )
                browser_record["copies"].append(
                    {"phase": "localhost", "index": index + 1, "text": clipboard, "status_text": "已复制"}
                )
                take_screenshot(f"copy-button-{index + 1:02d}.png")
            print("PASS localhost 真实点击：三个复制按钮均写入了精确代码文本", flush=True)

            context.set_offline(True)
            offline_request_start = len(browser_record["requests"])

            def block_external(route) -> None:
                scheme = urlsplit(route.request.url).scheme.lower()
                if scheme in {"http", "https"}:
                    browser_record["blocked_http"].append(route.request.url)
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", block_external)
            page.goto((site / "index.html").as_uri(), wait_until="load")
            require(page.evaluate("navigator.onLine") is False, "file:// 浏览器上下文没有断网")
            expect(page.locator("main h1")).to_contain_text("离线代码复制验收")
            file_buttons = page.get_by_role("button", name="复制代码", exact=True)
            file_statuses = page.locator(".copy-code-status")
            file_code_blocks = page.locator(".markdown-body pre.codehilite code")
            require(file_buttons.count() == len(CODE_BLOCKS), "file:// 页面缺少复制按钮")
            require(file_statuses.count() == len(CODE_BLOCKS), "file:// 页面缺少复制状态")
            require(file_code_blocks.count() == len(CODE_BLOCKS), "file:// 页面代码块数量不符合验收输入")
            require(
                [
                    file_code_blocks.nth(i).evaluate("element => element.textContent")
                    for i in range(len(CODE_BLOCKS))
                ]
                == list(CODE_BLOCKS),
                "file:// 页面离线显示的代码文本不完整",
            )
            take_screenshot("file-offline.png")
            page.evaluate(
                """() => {
                    Object.defineProperty(navigator, "clipboard", {
                        configurable: true,
                        value: {
                            writeText: () => Promise.reject(new Error("forced file:// fallback")),
                        },
                    });
                }"""
            )
            for index, expected in enumerate(CODE_BLOCKS):
                button = file_buttons.nth(index)
                button.click()
                status = file_statuses.nth(index)
                expect(status).to_have_text("代码已选中，请手动复制")
                selected = page.evaluate("window.getSelection().toString()")
                require(
                    selected == expected,
                    f"第 {index + 1} 个 file:// 复制按钮选中的代码文本不匹配：{selected!r}",
                )
                browser_record["copies"].append(
                    {
                        "phase": "file",
                        "index": index + 1,
                        "text": selected,
                        "status_text": "代码已选中，请手动复制",
                    }
                )
                take_screenshot(f"file-copy-button-{index + 1:02d}.png")
            offline_http_requests = [
                request
                for request in browser_record["requests"][offline_request_start:]
                if urlsplit(request).scheme.lower() in {"http", "https"}
            ]
            require(
                not browser_record["blocked_http"] and not offline_http_requests,
                "file:// 离线阅读期间发现 HTTP(S) 网络请求："
                f"blocked={browser_record['blocked_http']}, requests={offline_http_requests}",
            )
            require(not browser_record["console_errors"], f"浏览器 console.error：{browser_record['console_errors']}")
            require(not browser_record["page_errors"], f"浏览器页面异常：{browser_record['page_errors']}")
            print("PASS file:// 离线阅读：代码块完整且没有 HTTP(S) 请求或页面错误", flush=True)
            browser_record["server_log"] = server_log
        except Exception:
            try:
                if not page.is_closed():
                    take_screenshot("browser-failure.png")
            except Exception:
                browser_record["failure_screenshot_traceback"] = traceback.format_exc()
            browser_record["server_log"] = server_log
            raise
        finally:
            context.close()
            browser.close()
            server.shutdown()
            server.server_close()
            server_thread.join(timeout=5)


def main() -> int:
    temporary_root = Path(tempfile.gettempdir()).resolve()
    if temporary_root.is_relative_to(ROOT):
        alternatives = [Path("/tmp").resolve(), Path.home()]
        temporary_root = next(path for path in alternatives if not path.is_relative_to(ROOT))
    temporary_root.mkdir(parents=True, exist_ok=True)
    evidence = Path(tempfile.mkdtemp(prefix="doc-forge-offline-code-copy-", dir=temporary_root))
    distribution = evidence / "distribution"
    environment_path = evidence / "installed-environment"
    source = evidence / "input"
    site = evidence / "site"
    cli_cwd = evidence / "cli-working-directory"
    cli_cwd.mkdir()
    log_path = evidence / "verification.log"
    report_path = evidence / "verification.json"
    log_lines: list[str] = []
    report: dict[str, object] = {
        "started_at": datetime.now().astimezone().isoformat(),
        "passed": False,
        "exit_code": 1,
        "evidence": str(evidence),
        "repository": str(ROOT),
        "commands": [],
        "screenshots": [],
    }

    child_environment = os.environ.copy()
    inherited_cache = Path(child_environment.get("UV_CACHE_DIR", evidence / "uv-cache")).expanduser().resolve()
    child_environment.update(
        TMPDIR=str(evidence),
        UV_CACHE_DIR=str(inherited_cache if inherited_cache.is_relative_to(temporary_root) else evidence / "uv-cache"),
        PIP_CACHE_DIR=str(evidence / "pip-cache"),
        XDG_CACHE_HOME=str(evidence / "cache"),
        PYTHONPYCACHEPREFIX=str(evidence / "pycache"),
    )
    child_environment.pop("PYTHONPATH", None)
    child_environment.pop("PYTHONHOME", None)
    if not child_environment.get("PLAYWRIGHT_BROWSERS_PATH"):
        browser_cache = Path.home() / ".cache" / "ms-playwright"
        if browser_cache.is_dir():
            child_environment["PLAYWRIGHT_BROWSERS_PATH"] = str(browser_cache)

    def run(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        rendered = shlex.join(command)
        record: dict[str, object] = {
            "command": command,
            "cwd": str(cwd),
            "exit_code": None,
        }
        commands = report["commands"]
        assert isinstance(commands, list)
        commands.append(record)
        print(f"$ {rendered}  (cwd: {cwd})", flush=True)
        try:
            completed = subprocess.run(
                command,
                cwd=cwd,
                env=child_environment,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except Exception:
            record["exception"] = traceback.format_exc()
            raise
        record.update(exit_code=completed.returncode, stdout=completed.stdout, stderr=completed.stderr)
        prefix = evidence / f"command-{len(commands):02d}"
        for stream in ("stdout", "stderr"):
            stream_path = prefix.with_suffix(f".{stream}.txt")
            stream_path.write_text(record[stream], encoding="utf-8")
            record[f"{stream}_path"] = str(stream_path)
        log_lines.extend(
            [
                f"$ {rendered}",
                f"工作目录：{cwd}",
                f"退出码：{completed.returncode}",
                "标准输出：",
                completed.stdout,
                "标准错误：",
                completed.stderr,
                "",
            ]
        )
        if completed.stdout:
            print(completed.stdout, end="" if completed.stdout.endswith("\n") else "\n", flush=True)
        if completed.stderr:
            print(completed.stderr, end="" if completed.stderr.endswith("\n") else "\n", file=sys.stderr, flush=True)
        require(completed.returncode == 0, f"命令失败（退出码 {completed.returncode}）：{rendered}")
        return completed

    try:
        require(shutil.which("uv") is not None, "找不到 uv；请先安装 uv 并在 PATH 中提供该命令")
        require(not cli_cwd.resolve().is_relative_to(ROOT), "CLI 工作目录必须位于仓库之外")
        require(not source.resolve().is_relative_to(ROOT), "Markdown 输入必须位于仓库之外")
        require(not site.resolve().is_relative_to(ROOT), "构建输出必须位于仓库之外")

        distribution.mkdir()
        _make_source(source)
        report.update(source=str(source), site=str(site), cli_working_directory=str(cli_cwd))
        run(["uv", "build", "--wheel", "--out-dir", str(distribution)], ROOT)
        wheels = sorted(distribution.glob("*.whl"))
        require(len(wheels) == 1, f"预期恰好构建一个 wheel，实际找到 {len(wheels)} 个")
        wheel = wheels[0]
        report["wheel"] = str(wheel)

        run(["uv", "venv", "--python", sys.executable, str(environment_path)], evidence)
        python = environment_path / "bin" / "python"
        cli = environment_path / "bin" / "doc-forge"
        require(python.is_file(), "临时环境未生成 Python 命令")
        run(["uv", "pip", "install", "--python", str(python), str(wheel)], evidence)
        require(cli.is_file(), "安装 wheel 后未生成 doc-forge 命令")

        installed = run(
            [str(python), "-c", "import doc_forge; print(doc_forge.__file__)"], cli_cwd
        ).stdout.strip().splitlines()[-1]
        installed_path = Path(installed).resolve()
        require(
            installed_path.is_relative_to(environment_path.resolve())
            and not installed_path.is_relative_to(ROOT),
            f"CLI 导入的包不在隔离 wheel 环境中：{installed_path}",
        )
        report["installed_module"] = str(installed_path)
        report["installed_cli"] = str(cli.resolve())

        run([str(cli), "site", "build", str(source), "--out", str(site)], cli_cwd)
        index = site / "index.html"
        require(index.is_file(), f"正式 CLI 未生成主页：{index}")
        report["built_index"] = str(index)

        _check_browser(site, evidence, report)
        report["passed"] = True
    except Exception:
        report["traceback"] = traceback.format_exc()
        log_lines.append(report["traceback"])
        print(report["traceback"], file=sys.stderr)
    finally:
        report["finished_at"] = datetime.now().astimezone().isoformat()
        report["exit_code"] = 0 if report["passed"] else 1
        report["commands"] = report.get("commands", [])
        log_lines.extend(
            [
                "浏览器与验收记录：",
                json.dumps(report.get("browser", {}), ensure_ascii=False, indent=2),
                f"最终退出码：{report['exit_code']}",
            ]
        )
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
        print(f"{'PASS' if report['passed'] else 'FAIL'} 验收报告：{report_path}")
        print(f"完整命令与浏览器日志：{log_path}")
        for screenshot in report["screenshots"]:
            print(f"浏览器截图：{screenshot}")
    return int(report["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
