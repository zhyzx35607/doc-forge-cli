#!/usr/bin/env python3
"""显式启动已安装的 doc-forge html，并用断网 Chromium 复验搬移后的中文互链图片包。"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import traceback
from urllib.parse import unquote, urljoin, urlsplit


TITLE = "中文离线图片包恢复验证"
IMAGE_ALT = "恢复流程示意图"
IMAGE = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="160">'
    '<rect width="320" height="160" rx="12" fill="#1d4ed8"/>'
    '<circle cx="70" cy="80" r="38" fill="#34d399"/>'
    '<path d="m50 80 14 14 29-30" fill="none" stroke="white" stroke-width="8"/>'
    '<text x="126" y="88" fill="white" font-size="22">离线恢复</text></svg>'
).encode("utf-8")


class ChineseHelpFormatter(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None) -> None:
        super().add_usage(usage, actions, groups, prefix="用法：")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run_cli(sources: tuple[Path, Path], output: Path, artifacts: Path, report: dict) -> None:
    found = shutil.which("doc-forge")
    require(found is not None, "PATH 中未找到已安装的 doc-forge 命令；请先安装项目。")
    executable = Path(found).resolve()
    working_directory = sources[0].parent
    command = [
        str(executable), "html", *map(str, sources),
        "--bundle", "--out", str(output), "--title", TITLE,
    ]
    stdout_path = artifacts / "cli.stdout.log"
    stderr_path = artifacts / "cli.stderr.log"
    record = {
        "command": command,
        "cwd": str(working_directory),
        "executable": str(executable),
        "exit_code": None,
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
    }
    report["commands"].append(record)
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    environment.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    print(f"$ {shlex.join(command)}", flush=True)
    try:
        with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
            result = subprocess.run(
                command, cwd=working_directory, env=environment, stdout=stdout, stderr=stderr,
                timeout=120, check=False,
            )
            record["exit_code"] = result.returncode
    except subprocess.TimeoutExpired as error:
        record["timeout_seconds"] = error.timeout
        raise RuntimeError("正式 HTML CLI 在 120 秒内没有完成。") from error
    finally:
        record["stdout"] = stdout_path.read_text(encoding="utf-8", errors="replace")
        record["stderr"] = stderr_path.read_text(encoding="utf-8", errors="replace")
        log = (
            f"$ {shlex.join(command)}\n工作目录：{working_directory}\n退出码：{record['exit_code']}\n"
            f"\n标准输出：\n{record['stdout']}\n标准错误：\n{record['stderr']}\n"
        )
        (artifacts / "cli.log").write_text(log, encoding="utf-8")
        print(log, flush=True)
    require(record["exit_code"] == 0, f"正式 HTML CLI 失败，退出码：{record['exit_code']}。")
    report["checks"]["official_cli_succeeded"] = True


def export_and_move(artifacts: Path, temporary_root: Path, report: dict) -> Path:
    moved = artifacts / "搬移 交付" / "客户 资料" / "多层 目录" / "离线 图片包"
    with tempfile.TemporaryDirectory(prefix="docforge-offline-images-fixture-", dir=temporary_root) as temporary:
        workspace = Path(temporary)
        source = workspace / "中文 源文档"
        image = source / "本地 图片" / "恢复 流程.svg"
        image.parent.mkdir(parents=True)
        image.write_bytes(IMAGE)
        first = source / "准备 指南.md"
        second = source / "恢复 验证.md"
        first.write_text(
            "# 恢复准备\n\n这是中文离线图片包的恢复准备页。\n\n"
            "## 开始准备\n\n"
            f"![{IMAGE_ALT}](<本地 图片/恢复 流程.svg>)\n\n"
            "[继续恢复](<恢复 验证.md#恢复验证>)\n",
            encoding="utf-8",
        )
        second.write_text(
            "# 恢复结果\n\n## 恢复验证\n\n"
            "目录已搬移，仍可点击链接并读取本地图片。\n\n"
            "[返回准备](<准备 指南.md#开始准备>)\n",
            encoding="utf-8",
        )
        output = workspace / "原始 导出" / "离线 图片包"
        report.update(source=str(source), original_bundle=str(output), moved_bundle=str(moved))
        report["fixture"] = {
            path.relative_to(source).as_posix(): path.read_text(encoding="utf-8")
            for path in (first, second, image)
        }
        run_cli((first, second), output, artifacts, report)
        require((output / "index.html").is_file(), "正式 CLI 没有生成文档包首页。")
        images = [path for path in (output / "_images").rglob("*") if path.is_file()]
        require(any(path.read_bytes() == IMAGE for path in images), "CLI 没有将本地图片复制到 _images。")
        moved.parent.mkdir(parents=True)
        shutil.move(str(output), str(moved))
        require(not output.exists(), "实际移动后，原始文档包路径仍然存在。")
        require(len(moved.parts) > len(output.parts), "搬移目标没有位于更深的目录。")
        require(" " in str(moved), "搬移目标路径缺少空格。")
        require((moved / "index.html").is_file(), "搬移后的文档包缺少首页。")
        report["checks"]["bundle_moved_to_deeper_spaced_path"] = True
        report["bundle_files"] = [
            path.relative_to(moved).as_posix() for path in sorted(moved.rglob("*")) if path.is_file()
        ]
    require(not source.exists() and not output.exists(), "临时源文件或原始导出路径仍然存在。")
    report["checks"]["original_paths_removed"] = True
    print(f"通过：实际移动目录包，删除临时源文件：{moved}", flush=True)
    return moved


def check_browser(bundle: Path, artifacts: Path, report: dict) -> None:
    try:
        from playwright.sync_api import expect, sync_playwright
    except ImportError as error:
        raise RuntimeError("缺少 Playwright Python 包；请先安装项目的测试依赖。") from error
    from smoke_offline_html import _find_chromium, _validate_screenshot

    browser_report = {
        "passed": False,
        "requests": [],
        "network_attempts": [],
        "request_failures": [],
        "console_errors": [],
        "page_errors": [],
        "links": [],
        "images": [],
    }
    report["browser"] = browser_report
    with sync_playwright() as playwright:
        executable = _find_chromium(playwright)
        browser_report["executable"] = str(executable or playwright.chromium.executable_path)
        options = {"headless": True}
        if executable is not None:
            options["executable_path"] = str(executable)
        browser = playwright.chromium.launch(**options)
        page = None
        try:
            context = browser.new_context(
                offline=True, service_workers="block", viewport={"width": 1280, "height": 900},
            )

            def block_network(route) -> None:
                if urlsplit(route.request.url).scheme.lower() not in {"file", "data"}:
                    browser_report["network_attempts"].append(route.request.url)
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", block_network)
            context.on("request", lambda request: browser_report["requests"].append(request.url))
            context.on("requestfailed", lambda request: browser_report["request_failures"].append({
                "url": request.url, "failure": request.failure,
            }))
            page = context.new_page()
            page.set_default_timeout(10_000)
            page.set_default_navigation_timeout(20_000)
            page.on("pageerror", lambda error: browser_report["page_errors"].append(str(error)))
            page.on("console", lambda message: browser_report["console_errors"].append(message.text)
                    if message.type == "error" else None)
            page.on("websocket", lambda socket: browser_report["network_attempts"].append(socket.url))

            def screenshot(name: str) -> None:
                destination = artifacts / name
                page.screenshot(path=str(destination), full_page=True)
                _validate_screenshot(destination)
                report["screenshots"].append(str(destination))

            def follow_link(name: str, heading: str, fragment: str) -> None:
                link = page.get_by_role("link", name=name, exact=True)
                href = link.get_attribute("href") or ""
                target = urljoin(page.url, href)
                parsed = urlsplit(target)
                require(parsed.scheme == "file" and parsed.path.endswith(".html"),
                        f"跨篇链接没有指向本地 HTML：{target}")
                require(Path(unquote(parsed.path)).resolve().is_relative_to(bundle),
                        f"跨篇链接指向了搬移文档包以外的位置：{target}")
                require(unquote(parsed.fragment) == fragment, f"跨篇链接丢失中文锚点：{target}")
                link.click()
                expect(page.locator("main h1")).to_contain_text(heading)
                expect(page.locator(f"#{fragment}:target")).to_be_visible()
                require(unquote(page.url) == unquote(target), f"点击后没有到达目标页面：{page.url}")
                browser_report["links"].append({"name": name, "href": href, "landed_url": page.url})

            page.goto((bundle / "index.html").as_uri(), wait_until="load")
            require(page.evaluate("navigator.onLine") is False, "Chromium 没有处于断网状态。")
            expect(page).to_have_title(TITLE)
            expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
            links = page.get_by_role("navigation", name="文档目录").get_by_role("link")
            expect(links).to_have_count(2)
            screenshot("01-中文目录.png")
            links.first.click()
            expect(page.locator("main h1")).to_contain_text("恢复准备")
            expect(page.locator("main")).to_contain_text("这是中文离线图片包的恢复准备页。")
            image = page.get_by_role("img", name=IMAGE_ALT, exact=True)
            expect(image).to_be_visible()
            image.evaluate("async element => { await element.decode(); }")
            expect(image).to_have_js_property("complete", True)
            dimensions = image.evaluate("element => [element.naturalWidth, element.naturalHeight]")
            require(dimensions == [320, 160], f"本地图片没有按预期解码：{dimensions}")
            image_source = image.get_attribute("src") or ""
            require(not urlsplit(image_source).scheme and not image_source.startswith(("/", "\\")),
                    f"图片不是相对路径：{image_source}")
            image_path = Path(unquote(urlsplit(urljoin(page.url, image_source)).path)).resolve()
            require(image_path.is_relative_to(bundle / "_images"), f"图片不在搬移包的 _images 内：{image_path}")
            require(image_path.read_bytes() == IMAGE, "搬移后的图片与本地测试图片内容不同。")
            browser_report["images"].append({
                "alt": IMAGE_ALT, "src": image_source, "decoded": True,
                "natural_width": dimensions[0], "natural_height": dimensions[1],
            })
            screenshot("02-本地图片解码.png")
            report["checks"]["local_image_visible_and_decoded"] = True
            follow_link("继续恢复", "恢复结果", "恢复验证")
            expect(page.locator("main")).to_contain_text("目录已搬移，仍可点击链接并读取本地图片。")
            screenshot("03-跨篇中文锚点.png")
            follow_link("返回准备", "恢复准备", "开始准备")
            expect(page.get_by_role("img", name=IMAGE_ALT, exact=True)).to_be_visible()
            screenshot("04-返回准备.png")
            report["checks"]["chinese_links_clicked_both_ways"] = True

            require(bool(browser_report["requests"]), "Chromium 没有记录到本地页面请求。")
            for url in browser_report["requests"]:
                parsed = urlsplit(url)
                require(parsed.scheme in {"file", "data"}, f"出现非本地请求：{url}")
                if parsed.scheme == "file":
                    require(not parsed.netloc and Path(unquote(parsed.path)).resolve().is_relative_to(bundle),
                            f"页面读取了搬移包以外的文件：{url}")
            for key, label in (
                ("network_attempts", "外部网络请求"), ("request_failures", "请求失败"),
                ("console_errors", "控制台错误"), ("page_errors", "页面错误"),
            ):
                require(not browser_report[key], f"Chromium 出现{label}：{browser_report[key]}")
            report["checks"]["offline_without_external_requests_or_page_errors"] = True
            browser_report["passed"] = True
        except Exception:
            if page is not None:
                try:
                    screenshot("failure.png")
                except Exception as error:
                    browser_report["failure_screenshot_error"] = str(error)
            raise
        finally:
            browser.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, add_help=False, formatter_class=ChineseHelpFormatter)
    options = parser.add_argument_group("选项")
    options.add_argument("-h", "--help", action="help", help="显示此帮助信息并退出。")
    options.add_argument("--launch", action="store_true", help="实际运行已安装的正式 CLI、移动目录包并启动 Chromium。")
    options.add_argument("--artifacts", type=Path, metavar="目录",
                         help="持久化证据的父目录；每次新建独立子目录，默认保留在 TMPDIR 中。")
    arguments = parser.parse_args()
    if not arguments.launch:
        parser.print_help()
        return 0

    try:
        temporary_root = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).expanduser().resolve()
        temporary_root.mkdir(parents=True, exist_ok=True)
        root = (arguments.artifacts or temporary_root).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        artifacts = Path(tempfile.mkdtemp(prefix="docforge-offline-images-recovery-", dir=root))
    except OSError as error:
        print(f"失败：无法创建证据目录：{error}", file=sys.stderr, flush=True)
        return 1
    report = {"passed": False, "artifacts": str(artifacts), "commands": [], "checks": {}, "screenshots": []}
    print(f"持久化证据目录：{artifacts}", flush=True)
    try:
        bundle = export_and_move(artifacts, temporary_root, report)
        check_browser(bundle, artifacts, report)
        report["passed"] = True
    except Exception as error:
        report["error"] = f"{type(error).__name__}: {error}"
        report["traceback"] = traceback.format_exc()
        print(f"失败：{report['error']}", file=sys.stderr, flush=True)
    finally:
        (artifacts / "verification.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        print(f"{'通过' if report['passed'] else '失败'}：验证报告：{artifacts / 'verification.json'}", flush=True)
        if (artifacts / "cli.log").is_file():
            print(f"完整 CLI 日志：{artifacts / 'cli.log'}", flush=True)
        for screenshot in report["screenshots"]:
            print(f"Chromium 截图：{screenshot}", flush=True)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
