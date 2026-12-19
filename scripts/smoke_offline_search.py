#!/usr/bin/env python3
"""使用已安装的 doc-forge 和缓存 Chromium，验收目录及 ZIP 的离线全文搜索。"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import traceback
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

from smoke_offline_html import _find_chromium


ATTACHMENT = "离线交付附件：请逐项确认内容完整。\n".encode()
QUERIES = (
    ("中文", "青色山脊云图", "设备维护指南 · 校对流程", "指南/设备维护.html", "校对流程", 1),
    ("英文", "cobalt kestrel telemetry", "运行手册 · 验收流程", "英文/运行手册.html", "验收流程", 3),
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def manifest(directory: Path) -> dict[str, str]:
    return {
        path.relative_to(directory).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.rglob("*")) if path.is_file()
    }


def create_source(source: Path) -> None:
    files = {
        "index.md": (
            "# 离线交付指南\n\n接收者无需联网即可阅读和搜索。\n\n"
            "[设备维护](指南/设备维护.md) · [运行手册](英文/运行手册.md)\n\n"
            "![安装示意](图片/安装示意.svg)\n\n"
            '<a href="附件/交付清单.zip" download="交付清单.zip">下载交付清单</a>\n'
        ),
        "指南/设备维护.md": "# 设备维护指南\n\n## 校对流程\n\n这段正文包含青色山脊云图，用于验证中文全文搜索。\n",
        "英文/运行手册.md": "# 运行手册\n\n## 验收流程\n\n正文中的 cobalt kestrel telemetry 用于验证英文全文搜索。\n",
        "图片/安装示意.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="96" height="48"><rect width="96" height="48" fill="#267d91"/></svg>',
    }
    for relative, content in files.items():
        destination = source / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
    (source / "附件").mkdir()
    with zipfile.ZipFile(source / "附件/交付清单.zip", "w", zipfile.ZIP_DEFLATED) as attachment:
        attachment.writestr("交付清单.txt", ATTACHMENT)


def run_cli(arguments: list[str], evidence: Path, report: dict) -> None:
    command = [report["executable"], *arguments]
    record = {"command": command, "cwd": str(evidence)}
    report["commands"].append(record)
    completed = subprocess.run(command, cwd=evidence, capture_output=True, text=True, encoding="utf-8")
    record.update(exit_code=completed.returncode, stdout=completed.stdout, stderr=completed.stderr)
    prefix = evidence / f"命令-{len(report['commands'])}"
    for stream in ("stdout", "stderr"):
        output = prefix.with_suffix(f".{stream}.txt")
        output.write_text(record[stream], encoding="utf-8")
        record[f"{stream}_path"] = str(output)
    require(completed.returncode == 0, f"正式 CLI 失败：{shlex.join(command)}")


def check_delivery(browser, delivery: Path, label: str, evidence: Path, report: dict) -> None:
    from playwright.sync_api import expect

    record = {"label": label, "path": str(delivery), "requests": [], "network_attempts": [],
              "request_failures": [], "console_errors": [], "page_errors": [], "screenshots": [], "queries": []}
    report["deliveries"].append(record)
    context = browser.new_context(accept_downloads=True)
    context.set_offline(True)

    def block_network(route) -> None:
        if urlsplit(route.request.url).scheme.lower() in {"http", "https", "ws", "wss"}:
            record["network_attempts"].append(route.request.url)
            route.abort()
        else:
            route.continue_()

    context.route("**/*", block_network)
    context.on("request", lambda request: record["requests"].append(request.url))
    context.on("requestfailed", lambda request: record["request_failures"].append(
        {"url": request.url, "failure": request.failure}))
    page = context.new_page()
    page.set_default_timeout(10_000)
    page.on("console", lambda message: record["console_errors"].append(message.text) if message.type == "error" else None)
    page.on("pageerror", lambda error: record["page_errors"].append(str(error)))
    page.on("websocket", lambda socket: record["network_attempts"].append(socket.url))

    def screenshot(name: str) -> None:
        output = evidence / f"{label}-{name}.png"
        page.screenshot(path=output, full_page=True)
        record["screenshots"].append(str(output))

    try:
        homepage = (delivery / "index.html").as_uri()
        page.goto(homepage, wait_until="load")
        require(page.evaluate("navigator.onLine") is False, "浏览器没有断网")
        require(page.locator('link[rel="stylesheet"]').evaluate("element => element.sheet !== null"), "样式表未加载")
        content_link = page.locator("main").get_by_role("link", name="设备维护", exact=True)
        record["content_link"] = {"href": content_link.get_attribute("href")}
        content_link.click()
        expect(page.locator("main h1")).to_contain_text("设备维护指南")
        content_path = Path(unquote(urlsplit(page.url).path)).resolve()
        require(content_path == (delivery / "指南/设备维护.html").resolve(), "正文 Markdown 链接跳转错误")
        record["content_link"]["destination"] = page.url
        screenshot("正文链接")
        page.goto(homepage, wait_until="load")
        for language, query, title, relative, section, marks in QUERIES:
            search = page.locator("#site-search")
            search.fill(query)
            results = page.locator("#search-results a.search-result")
            expect(results).to_have_count(1)
            expect(results.locator(".search-result-title")).to_have_text(title)
            expect(results.locator(".search-result-path")).to_have_text(relative)
            expect(results.locator(".search-result-excerpt")).to_contain_text(query)
            highlighted = results.locator(".search-result-excerpt mark").all_text_contents()
            require(len(highlighted) >= marks, f"{language}正文关键词没有高亮")
            require(all(term in highlighted for term in query.split()), f"{language}关键词高亮内容错误")
            result = {"query": query, "title": title, "path": relative, "section": section,
                      "excerpt": results.locator(".search-result-excerpt").inner_text(), "marks": highlighted,
                      "href": results.get_attribute("href")}
            screenshot(f"{language}搜索")
            results.click()
            page.wait_for_function("expected => decodeURIComponent(location.hash.slice(1)) === expected", arg=section)
            actual = Path(unquote(urlsplit(page.url).path)).resolve()
            require(actual == (delivery / relative).resolve(), f"{language}结果跳转到错误页面：{page.url}")
            target = page.locator(f"main [id='{section}']")
            expect(target).to_be_visible()
            expect(target).to_be_in_viewport()
            expect(page.locator("main")).to_contain_text(query)
            result["destination"] = page.url
            record["queries"].append(result)
            screenshot(f"{language}跳转")
        page.locator("#site-search").fill("从未出现的检索词-no-match-76219")
        expect(page.locator("#search-results a.search-result")).to_have_count(0)
        expect(page.locator("#search-status")).to_have_text("没有找到匹配内容")
        screenshot("无匹配结果")
        record["empty_status"] = page.locator("#search-status").inner_text()
        page.goto(homepage, wait_until="load")
        image = page.locator("main img")
        expect(image).to_be_visible()
        expect(image).to_have_js_property("complete", True)
        require(image.evaluate("element => element.naturalWidth") == 96, "本地图片没有加载")
        image_path = Path(unquote(urlsplit(image.evaluate("element => element.currentSrc")).path)).resolve()
        require(image_path == (delivery / "图片/安装示意.svg").resolve(), "图片没有从交付目录加载")
        with page.expect_download() as download_info:
            page.get_by_role("link", name="下载交付清单", exact=True).click()
        download = download_info.value
        attachment_path = delivery / "附件/交付清单.zip"
        require(download.url == attachment_path.as_uri(), "附件没有从交付目录下载")
        require(download.failure() is None, "附件下载失败")
        downloaded = evidence / f"{label}-交付清单.zip"
        download.save_as(downloaded)
        require(downloaded.read_bytes() == attachment_path.read_bytes(), "下载附件字节不一致")
        with zipfile.ZipFile(downloaded) as attachment:
            require(attachment.read("交付清单.txt") == ATTACHMENT, "下载附件内的清单内容不一致")
        record.update(image_path=str(image_path), download_path=str(downloaded),
                      download_url=download.url, download_name=download.suggested_filename,
                      download_sha256=hashlib.sha256(downloaded.read_bytes()).hexdigest())
        screenshot("本地图片和附件")
        network = [url for url in record["requests"] if urlsplit(url).scheme.lower() in {"http", "https", "ws", "wss"}]
        require(not network and not record["network_attempts"], "页面尝试访问网络")
        record["download_navigation_aborts"] = [failure for failure in record["request_failures"]
            if failure == {"url": download.url, "failure": "net::ERR_ABORTED"}]
        record["unexpected_request_failures"] = [failure for failure in record["request_failures"]
            if failure not in record["download_navigation_aborts"]]
        require(not record["unexpected_request_failures"], f"本地请求失败：{record['unexpected_request_failures']}")
        require(not record["console_errors"] and not record["page_errors"], "浏览器发生控制台或页面错误")
        record["passed"] = True
        print(f"PASS {label}：正文链接、中英文正文搜索、高亮、章节跳转、空结果、图片和附件下载；无网络请求或页面错误")
    except Exception:
        record["traceback"] = traceback.format_exc()
        try:
            screenshot("失败现场")
        except Exception:
            record["screenshot_error"] = traceback.format_exc()
        raise
    finally:
        context.close()


def main() -> int:
    evidence = Path(tempfile.mkdtemp(prefix="doc-forge-offline-search-", dir=tempfile.gettempdir())).resolve()
    print(f"证据目录：{evidence}", flush=True)
    source, built = evidence / "中文源文档", evidence / "原始构建站点"
    directory, archive, extracted = evidence / "目录交付", evidence / "站点交付.zip", evidence / "ZIP解压交付"
    report_path, text_path = evidence / "验收报告.json", evidence / "验收报告.txt"
    report = {"started_at": datetime.now().astimezone().isoformat(), "passed": False, "commands": [], "deliveries": [],
              "artifacts": {"evidence": str(evidence), "source": str(source), "built": str(built),
                            "directory": str(directory), "archive": str(archive), "extracted": str(extracted),
                            "json_report": str(report_path), "text_report": str(text_path)}}
    try:
        executable = shutil.which("doc-forge")
        require(executable is not None, "PATH 中找不到已安装的 doc-forge 控制台命令")
        report["executable"] = str(Path(executable).absolute())
        create_source(source)
        report["source_before"] = manifest(source)
        run_cli(["site", "build", str(source), "--out", str(built)], evidence, report)
        run_cli(["site", "bundle", str(built), "--out", str(directory)], evidence, report)
        run_cli(["site", "bundle", str(built), "--out", str(archive)], evidence, report)
        report["source_after"] = manifest(source)
        require(report["source_before"] == report["source_after"], "构建或打包修改了源目录")
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(extracted)
        report["manifests"] = {label: manifest(path) for label, path in (("built", built), ("directory", directory), ("extracted", extracted))}
        require(report["manifests"]["built"] == report["manifests"]["directory"] == report["manifests"]["extracted"], "目录或 ZIP 交付的 SHA-256 清单不一致")
        isolation = evidence / "隔离原件"
        isolation.mkdir()
        report["original_paths"] = {"source": str(source), "built": str(built)}
        for name, original in (("source", source), ("built", built)):
            report["artifacts"][name] = str(original.rename(isolation / original.name))
        report["originals_isolated"] = not source.exists() and not built.exists()
        require(report["originals_isolated"], "源目录或原始构建目录没有隔离")
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser_path = _find_chromium(playwright) or Path(playwright.chromium.executable_path)
            require(browser_path.is_file(), f"找不到已安装的 Chromium：{browser_path}")
            report["browser"] = str(browser_path)
            report["browser_cache"] = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "~/.cache/ms-playwright")
            browser = playwright.chromium.launch(headless=True, executable_path=str(browser_path))
            try:
                for label, delivery in (("目录交付", directory), ("ZIP交付", extracted)):
                    check_delivery(browser, delivery, label, evidence, report)
            finally:
                browser.close()
        report["passed"] = True
    except Exception:
        report["traceback"] = traceback.format_exc()
        print(report["traceback"], file=sys.stderr)
    finally:
        report["finished_at"] = datetime.now().astimezone().isoformat()
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        lines = [f"离线全文搜索验收：{'通过' if report['passed'] else '失败'}", f"证据目录：{evidence}",
                 f"JSON 报告：{report_path}", f"源目录及原始站点已隔离并保留：{report.get('originals_isolated', False)}"]
        for record in report["commands"]:
            lines.extend([f"命令：{shlex.join(record['command'])}", f"工作目录：{record['cwd']}",
                          f"退出码：{record.get('exit_code', '未执行完成')}", f"标准输出：{record.get('stdout', '')}",
                          f"标准错误：{record.get('stderr', '')}"])
        for record in report["deliveries"]:
            lines.extend([f"{record['label']}：{'通过' if record.get('passed') else '失败'}", f"交付目录：{record['path']}",
                          *[f"截图：{path}" for path in record["screenshots"]]])
        lines.extend(["产物路径：", json.dumps(report["artifacts"], ensure_ascii=False, indent=2), report.get("traceback", "")])
        text_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{'PASS' if report['passed'] else 'FAIL'} 验收报告：{report_path}\n中文报告：{text_path}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
