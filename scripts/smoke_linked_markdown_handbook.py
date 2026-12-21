#!/usr/bin/env python3
"""隔离安装正式 CLI，并用缓存 Chromium 验证搬移后的中文互链离线手册。"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from smoke_assemble_handbook import cli_environment, require, run_command, snapshot
from smoke_offline_html import _find_chromium, _validate_screenshot


IMAGE_NAME = "本地 图片/流程 图.svg"


def create_sources(source: Path) -> tuple[Path, Path]:
    first = source / "第一 阶段" / "重复 手册.md"
    second = source / "第二 阶段" / "重复 手册.md"
    fixtures = {
        first: (
            "# 安装准备\n\n请先核对中文离线手册的交付内容。\n\n"
            "[继续安装](<../第二 阶段/重复 手册.md#安装完成>)\n\n"
            f"![安装准备示意图](<{IMAGE_NAME}>)\n"
        ),
        second: (
            "# 安装验证\n\n## 安装完成\n\n本地安装已经完成，可以断网交付。\n\n"
            f"![安装完成示意图](<{IMAGE_NAME}>)\n\n"
            "[返回准备](<../第一 阶段/重复 手册.md#安装准备>)\n"
        ),
        first.parent / IMAGE_NAME: (
            '<svg xmlns="http://www.w3.org/2000/svg" width="160" height="80">'
            '<title>准备流程</title><rect width="160" height="80" fill="#2563eb"/></svg>'
        ),
        second.parent / IMAGE_NAME: (
            '<svg xmlns="http://www.w3.org/2000/svg" width="240" height="120">'
            '<title>完成流程</title><rect width="240" height="120" fill="#059669"/></svg>'
        ),
    }
    for destination, content in fixtures.items():
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
    return first, second


def check_browser(bundle: Path, evidence: Path, report: dict) -> None:
    try:
        from playwright.sync_api import expect, sync_playwright
    except ImportError as error:
        raise RuntimeError("需要已有 Playwright Python 包和缓存 Chromium；此脚本不会下载浏览器。") from error

    browser_report = {
        "requests": [], "network_attempts": [], "request_failures": [],
        "console_errors": [], "page_errors": [], "screenshots": [],
    }
    report["browser"] = browser_report
    with sync_playwright() as playwright:
        executable = _find_chromium(playwright) or Path(playwright.chromium.executable_path)
        browser_report["executable"] = str(executable)
        browser = playwright.chromium.launch(headless=True, executable_path=str(executable))
        try:
            context = browser.new_context(offline=True)

            def block_network(route) -> None:
                if urlsplit(route.request.url).scheme.lower() not in {"file", "data"}:
                    browser_report["network_attempts"].append(route.request.url)
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", block_network)
            context.on("request", lambda request: browser_report["requests"].append(request.url))
            context.on("requestfailed", lambda request: browser_report["request_failures"].append(
                {"url": request.url, "failure": request.failure}
            ))
            page = context.new_page()
            page.set_default_timeout(10_000)
            page.on("console", lambda message: browser_report["console_errors"].append(message.text)
                    if message.type == "error" else None)
            page.on("pageerror", lambda error: browser_report["page_errors"].append(str(error)))

            def screenshot(name: str) -> None:
                destination = evidence / "截图" / f"{name}.png"
                destination.parent.mkdir(exist_ok=True)
                page.screenshot(path=str(destination), full_page=True)
                _validate_screenshot(destination)
                browser_report["screenshots"].append(destination.relative_to(evidence).as_posix())

            def check_image(alt: str, width: int, height: int) -> str:
                image = page.get_by_role("img", name=alt, exact=True)
                expect(image).to_be_visible()
                expect(image).to_have_js_property("complete", True)
                expect(image).to_have_js_property("naturalWidth", width)
                expect(image).to_have_js_property("naturalHeight", height)
                source = image.get_attribute("src") or ""
                require(source.startswith("_images/"), f"本地图片没有使用包内相对路径：{source}")
                require((bundle / unquote(source)).is_file(), f"包内图片不存在：{source}")
                return source

            page.goto((bundle / "index.html").as_uri(), wait_until="load")
            require(page.evaluate("navigator.onLine") is False, "浏览器没有处于离线状态。")
            expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
            expect(page).to_have_title("中文互链离线手册")
            links = page.get_by_role("navigation", name="文档目录").get_by_role("link")
            expect(links).to_have_count(2)
            destinations = [urljoin(page.url, links.nth(index).get_attribute("href") or "")
                            for index in range(2)]
            require(len(set(destinations)) == 2, "同名 Markdown 覆盖了同一个 HTML 页面。")
            require(all(urlsplit(target).path.endswith(".html") for target in destinations),
                    "首页链接没有指向 HTML 页面。")
            screenshot("文档目录")
            links.first.click()
            expect(page.locator("main h1")).to_contain_text("安装准备")
            expect(page.locator("main")).to_contain_text("请先核对中文离线手册的交付内容。")
            first_image = check_image("安装准备示意图", 160, 80)
            screenshot("安装准备")

            next_link = page.get_by_role("link", name="继续安装", exact=True)
            target = urlsplit(urljoin(page.url, next_link.get_attribute("href") or ""))
            require(target.path == urlsplit(destinations[1]).path, "跨篇链接没有指向第二个同名页面。")
            require(unquote(target.fragment) == "安装完成", "跨篇链接丢失了中文锚点。")
            next_link.click()
            expect(page.locator("main h1")).to_contain_text("安装验证")
            expect(page.locator("main")).to_contain_text("本地安装已经完成，可以断网交付。")
            expect(page.locator("#安装完成:target")).to_be_visible()
            second_image = check_image("安装完成示意图", 240, 120)
            require(first_image != second_image, "不同子目录的同名图片被错误地合并或覆盖。")
            screenshot("跨篇中文锚点")
            page.get_by_role("link", name="返回准备", exact=True).click()
            expect(page.locator("#安装准备:target")).to_be_visible()
            expect(page.locator("main h1")).to_contain_text("安装准备")

            requests = browser_report["requests"]
            require(requests, "没有记录到本地页面请求。")
            for url in requests:
                parsed = urlsplit(url)
                require(parsed.scheme.lower() in {"file", "data"}, f"出现非本地请求：{url}")
                if parsed.scheme.lower() == "file":
                    requested = Path(unquote(parsed.path)).resolve()
                    require(requested.is_relative_to(bundle), f"页面访问了搬移文档包以外的文件：{url}")
            for key in ("network_attempts", "request_failures", "console_errors", "page_errors"):
                require(not browser_report[key], f"离线浏览出现 {key}：{browser_report[key]}")
            browser_report["passed"] = True
            print("PASS 中文首页、跨篇链接及锚点、同名本地图片、零网络请求与零页面错误", flush=True)
        finally:
            browser.close()


def smoke(work: Path, evidence: Path, report: dict) -> None:
    environment = cli_environment(work, clean_install=True)
    report["executable"] = shutil.which("doc-forge", path=environment["PATH"])
    shutil.rmtree(work / "安装源码")
    source = evidence / "嵌套 源文档" / "中文 手册"
    sources = create_sources(source)
    original = snapshot(source)
    output = evidence / "原始 产物" / "离线 手册"
    command = [
        "doc-forge", "html", *[str(path.relative_to(evidence)) for path in sources],
        "--bundle", "--out", str(output.relative_to(evidence)),
        "--title", "中文互链离线手册",
    ]
    report["command"] = command
    report["stdout"] = run_command(command, evidence, environment)
    require(snapshot(source) == original, "CLI 修改了源 Markdown 或图片。")
    require((output / "index.html").is_file(), "没有生成文档包首页。")
    require(
        {path.name for path in output.glob("*.html")} == {
            "index.html", "print.html", "重复 手册.html", "重复 手册-2.html",
        },
        "同名 Markdown 没有生成两个独立页面、首页和整本打印页。",
    )
    require(len(list((output / "_images").iterdir())) == 2, "没有保留两份同名但不同内容的本地图片。")
    report["source_unchanged"] = True
    report["source_manifest"] = original
    manifest = snapshot(output)
    moved = evidence / "搬移 交付" / "离线 手册"
    moved.parent.mkdir()
    output.rename(moved)
    isolated = evidence / "隔离 原件"
    isolated.mkdir()
    source.rename(isolated / source.name)
    require(not source.exists() and not output.exists(), "原始源文件或构建路径没有被隔离。")
    require(snapshot(moved) == manifest, "搬移改变了文档包内容。")
    report["original_paths_isolated"] = True
    report["bundle_manifest"] = manifest
    report["bundle"] = moved.relative_to(evidence).as_posix()
    print("PASS 正式安装入口、中文空格嵌套路径、源文件不变、原路径隔离与产物搬移", flush=True)
    check_browser(moved, evidence, report)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path,
                        help="将源 fixture、搬移后的手册、截图及 JSON 报告保留到指定的新目录。")
    arguments = parser.parse_args()
    retained = arguments.output_dir.expanduser().resolve() if arguments.output_dir else None
    if retained is not None and retained.exists():
        parser.error("--output-dir 必须指定尚不存在的目录，以免覆盖现有文件。")
    temporary_root = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).expanduser().resolve()
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="doc-forge-linked-handbook-", dir=temporary_root) as temporary:
        work = Path(temporary)
        evidence = work / "验收 记录"
        evidence.mkdir()
        report = {"passed": False}
        try:
            smoke(work, evidence, report)
            report["passed"] = True
        except Exception as error:
            report["error"] = f"{type(error).__name__}: {error}"
            print(f"FAIL 中文互链离线手册：{report['error']}", file=sys.stderr, flush=True)
        finally:
            (evidence / "verification.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
            )
            if retained is not None:
                shutil.copytree(evidence, retained)
                print(f"源 fixture、可移动手册、截图与验收报告：{retained}", flush=True)
        return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
