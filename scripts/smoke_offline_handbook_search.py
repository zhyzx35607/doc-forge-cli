#!/usr/bin/env python3
"""使用正式 CLI 和缓存 Chromium，验证中文手册搬移后的离线全文搜索。"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import traceback
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from smoke_offline_html import _find_chromium


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/offline_handbook_search"
SITE_TITLE = "中文阅读手册"
QUERY = "离线检索"
TARGETS = (
    ("入门指南", "入门 指南.html", "本地阅读"),
    ("入门指南", "入门 指南.html", "交付同事"),
    ("运维手册", "运维手册.html", "故障排查"),
)
PAGE_HEADINGS = {
    "index.html": "项目阅读手册",
    "入门 指南.html": "入门指南",
    "运维手册.html": "运维手册",
}
SRCSET_PAGE = "入门 指南.html"
SRCSET_IMAGE = "assets/流程,逗号.svg"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def manifest(directory: Path) -> dict[str, str]:
    return {
        path.relative_to(directory).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.rglob("*")) if path.is_file()
    }


def add_srcset_fixture(source: Path) -> None:
    shutil.copyfile(source / "assets/阅读流程.svg", source / SRCSET_IMAGE)
    with (source / Path(SRCSET_PAGE).with_suffix(".md")).open("a", encoding="utf-8") as document:
        document.write(f'\n\n<img srcset="{SRCSET_IMAGE} 1x" alt="响应式阅读流程图">\n')


def local_path(url: str) -> Path:
    location = urlsplit(url)
    require(location.scheme == "file", f"不是本地 file:// 地址：{url}")
    return Path(unquote(location.path)).resolve()


def portable_text(text: str, evidence: Path) -> str:
    replacements = [(sys.executable, "<PYTHON>")]
    for directory, replacement in (
        (evidence, "."), (ROOT, "<REPOSITORY>"), (Path(sys.prefix), "<PYTHON_PREFIX>"),
        (Path(sys.base_prefix), "<BASE_PYTHON_PREFIX>"), (Path.home(), "<HOME>"),
        (Path(tempfile.gettempdir()).resolve(), "<TMPDIR>"),
    ):
        uri_alias = "LOCAL_EXPORT" if directory == evidence else replacement.strip("<>")
        replacements.extend([(str(directory), replacement), (directory.as_uri(), "file:///" + uri_alias)])
    for original, replacement in sorted(replacements, key=lambda item: len(item[0]), reverse=True):
        text = text.replace(original, replacement)
    return text


def run_cli(arguments: list[str], evidence: Path, report: dict, log: list[str]) -> None:
    command = [sys.executable, "-m", "doc_forge", *arguments]
    record = {"command": command, "cwd": str(ROOT), "exit_code": None}
    report["commands"].append(record)
    completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=False)
    record["exit_code"] = completed.returncode
    log.extend([f"正式 CLI：{subprocess.list2cmdline(command)}", f"退出码：{completed.returncode}"])
    for stream in ("stdout", "stderr"):
        relative = f"logs/{len(report['commands']):02d}-{stream}.txt"
        content = getattr(completed, stream)
        (evidence / relative).write_text(portable_text(content, evidence), encoding="utf-8")
        record[stream] = relative
        log.extend([f"{stream}：{relative}", content])
    require(completed.returncode == 0, f"正式 CLI 失败，详见 {record['stderr']}")


def portable_url(url: str, evidence: Path) -> str:
    location = urlsplit(url)
    if location.scheme == "file":
        path = local_path(url)
        if path.is_relative_to(evidence):
            relative = path.relative_to(evidence).as_posix()
            return relative + ("#" + unquote(location.fragment) if location.fragment else "")
    return url


def check_heading(heading, expected: str) -> str:
    from playwright.sync_api import expect

    expect(heading).to_contain_text(expected)
    actual = heading.evaluate("""element => {
        const copy = element.cloneNode(true);
        copy.querySelectorAll('.heading-anchor').forEach(anchor => anchor.remove());
        return copy.textContent.trim();
    }""")
    require(actual == expected, f"正文标题不匹配：{actual} != {expected}")
    return actual


def check_page_metadata(page, relative: str) -> dict[str, str]:
    from playwright.sync_api import expect

    heading = page.locator("main h1")
    expect(heading).to_be_visible()
    actual_heading = check_heading(heading, PAGE_HEADINGS[relative])
    expect(page).to_have_title(f"{PAGE_HEADINGS[relative]} · {SITE_TITLE}")
    return {"path": relative, "heading": actual_heading, "title": page.title()}


def open_offline_context(browser, evidence: Path, record: dict):
    record.update(requests=[], network_attempts=[], request_failures=[], console_errors=[], page_errors=[])
    context = browser.new_context(offline=True, viewport={"width": 1440, "height": 1000}, service_workers="block")

    def block_network(route) -> None:
        if urlsplit(route.request.url).scheme.lower() in {"http", "https", "ws", "wss"}:
            record["network_attempts"].append(route.request.url)
            route.abort()
        else:
            route.continue_()

    context.route("**/*", block_network)
    context.on("request", lambda request: record["requests"].append(portable_url(request.url, evidence)))
    context.on("requestfailed", lambda request: record["request_failures"].append(
        {"url": portable_url(request.url, evidence), "failure": request.failure}))
    page = context.new_page()
    page.set_default_timeout(10_000)
    page.on("console", lambda message: record["console_errors"].append(message.text)
            if message.type == "error" else None)
    page.on("pageerror", lambda error: record["page_errors"].append(str(error)))
    page.on("websocket", lambda socket: record["network_attempts"].append(socket.url))
    return context, page


def check_offline_context(page, record: dict) -> None:
    require(page.evaluate("navigator.onLine") is False, "浏览器上下文没有断网")
    network_requests = [url for url in record["requests"] if urlsplit(url).scheme.lower() in {"http", "https", "ws", "wss"}]
    require(not network_requests and not record["network_attempts"], "页面尝试访问网络")
    require(not record["request_failures"], f"本地资源请求失败：{record['request_failures']}")
    require(not record["console_errors"] and not record["page_errors"], "浏览器产生控制台或页面错误")


def check_images(page, site: Path, relative: str, record: dict) -> None:
    from playwright.sync_api import expect

    srcset_image_decoded = False
    for image in page.locator("main img").all():
        expect(image).to_be_visible()
        expect(image).to_have_js_property("complete", True)
        image.evaluate("element => element.decode()")
        require(image.evaluate("element => element.naturalWidth > 0"), "本地图片解码失败")
        image_path = local_path(image.evaluate("element => element.currentSrc"))
        require(image_path.is_relative_to(site), "图片没有从站点目录加载")
        asset = image_path.relative_to(site).as_posix()
        if asset not in record["images"]:
            record["images"].append(asset)
        if relative == SRCSET_PAGE and asset == SRCSET_IMAGE:
            require(bool(image.get_attribute("srcset")), "图片没有使用 srcset 候选地址")
            srcset_image_decoded = True
            record["srcset_image"] = {"page": relative, "path": asset, "decoded": True}
    if relative == SRCSET_PAGE:
        require(srcset_image_decoded, "本次访问没有加载并解码 srcset 逗号文件名图片")


def check_original_build(browser, built: Path, evidence: Path, report: dict) -> None:
    record = {"path": built.relative_to(evidence).as_posix(), "pages": [], "images": []}
    report["original_build_browser"] = record
    context, page = open_offline_context(browser, evidence, record)
    try:
        for relative in PAGE_HEADINGS:
            page.goto((built / relative).as_uri(), wait_until="load")
            record["pages"].append(check_page_metadata(page, relative))
            check_images(page, built, relative, record)
        check_offline_context(page, record)
        record["passed"] = True
    except Exception:
        record["traceback"] = traceback.format_exc()
        raise
    finally:
        context.close()


def check_delivery(browser, delivery: Path, label: str, evidence: Path, report: dict) -> None:
    from playwright.sync_api import expect

    record = {"label": label, "path": delivery.relative_to(evidence).as_posix(), "screenshots": [],
              "results": [], "navigations": [], "content_links": [], "images": [], "page_metadata": []}
    report["deliveries"].append(record)
    context, page = open_offline_context(browser, evidence, record)

    def screenshot(name: str) -> None:
        relative = f"screenshots/{label}-{name}.png"
        page.screenshot(path=evidence / relative, full_page=True)
        record["screenshots"].append(relative)

    def follow_content_link(relative: str) -> None:
        before = portable_url(page.url, evidence)
        links = [link for link in page.locator("main a[href]").all()
                 if urlsplit(urljoin(page.url, link.get_attribute("href"))).scheme == "file"
                 and local_path(urljoin(page.url, link.get_attribute("href"))) == delivery / relative]
        require(bool(links), f"正文缺少指向 {relative} 的本地互链")
        links[0].click()
        require(local_path(page.url) == delivery / relative, "正文互链跳转错误")
        metadata = check_page_metadata(page, relative)
        if metadata not in record["page_metadata"]:
            record["page_metadata"].append(metadata)
        record["content_links"].append({"from": before, "to": portable_url(page.url, evidence)})
        check_images(page, delivery, relative, record)

    try:
        page.goto((delivery / "index.html").as_uri(), wait_until="load")
        require(page.evaluate("navigator.onLine") is False, "浏览器上下文没有断网")
        require(page.locator('link[rel="stylesheet"]').evaluate("element => element.sheet !== null"), "本地样式未加载")
        record["page_metadata"].append(check_page_metadata(page, "index.html"))
        check_images(page, delivery, "index.html", record)
        search = page.locator("#site-search")
        results = page.locator("#search-results a.search-result")
        status = page.locator("#search-status")
        search.fill(QUERY)
        expect(results).to_have_count(3)
        expect(status).to_have_text("找到 3 条结果")
        expected_titles = {f"{title} · {section}" for title, _, section in TARGETS}
        require(set(results.locator(".search-result-title").all_text_contents()) == expected_titles,
                "结果没有同时区分所属文档及同页不同章节")
        for result in results.all():
            excerpt = result.locator(".search-result-excerpt")
            expect(excerpt).to_contain_text(QUERY)
            expect(excerpt.locator("mark").filter(has_text=QUERY)).not_to_have_count(0)
            record["results"].append({"title": result.locator(".search-result-title").inner_text(),
                                      "path": result.locator(".search-result-path").inner_text(),
                                      "excerpt": excerpt.inner_text(), "href": result.get_attribute("href")})
        require({item["path"] for item in record["results"]} == {relative for _, relative, _ in TARGETS},
                "搜索没有覆盖两个不同文档")
        screenshot("01-中文跨文档及同页章节结果")

        for number, (title, relative, section) in enumerate(TARGETS, start=2):
            search.fill(QUERY)
            expect(results).to_have_count(3)
            result = results.filter(has=page.get_by_text(f"{title} · {section}", exact=True))
            expect(result).to_have_count(1)
            expect(result.locator(".search-result-path")).to_have_text(relative)
            destination = urljoin(page.url, result.get_attribute("href"))
            require(local_path(destination) == delivery / relative, "搜索结果 href 指向错误文档")
            require(unquote(urlsplit(destination).fragment) == section, "搜索结果 href 指向错误章节")
            before = portable_url(page.url, evidence)
            result.click()
            page.wait_for_function("section => decodeURIComponent(location.hash.slice(1)) === section", arg=section)
            require(local_path(page.url) == delivery / relative, f"{section} 跳到了错误文档")
            target = page.locator("main h2:target")
            expect(target).to_have_count(1)
            check_heading(target, section)
            expect(target).to_be_visible()
            expect(target).to_be_in_viewport()
            check_heading(page.locator("main h1"), title)
            check_images(page, delivery, relative, record)
            expect(search).to_have_value("")
            expect(page.locator("#search-panel")).to_be_hidden()
            bounds = target.bounding_box()
            require(bounds is not None and 0 <= bounds["y"] < 1000, "目标章节不在可阅读位置")
            record["navigations"].append({"from": before, "to": portable_url(page.url, evidence),
                                          "section": section, "target": True, "bounds": bounds})
            screenshot(f"{number:02d}-定位{section}")

        search.fill(QUERY)
        expect(results).to_have_count(3)
        search.fill("")
        expect(results).to_have_count(0)
        expect(status).to_have_text("输入关键词，搜索全部文档。")
        expect(page.locator("#search-empty")).to_be_visible()
        record["cleared"] = {"value": search.input_value(), "result_count": results.count(), "status": status.inner_text()}
        screenshot("05-清空查询")
        search.fill("不存在的手册关键词-no-match-76219")
        expect(results).to_have_count(0)
        expect(status).to_have_text("没有找到匹配内容")
        expect(page.locator("#search-empty")).to_be_visible()
        record["no_match"] = {"result_count": results.count(), "status": status.inner_text()}
        screenshot("06-无匹配结果")
        search.fill(QUERY)
        expect(results).to_have_count(3)
        record["recovered_result_count"] = results.count()
        page.goto((delivery / "index.html").as_uri(), wait_until="load")
        follow_content_link("入门 指南.html")
        follow_content_link("运维手册.html")
        follow_content_link("入门 指南.html")
        require("assets/阅读流程.svg" in record["images"], "没有验证示例的本地流程图片")
        screenshot("07-正文互链和本地图片")
        check_offline_context(page, record)
        record["passed"] = True
        print(f"PASS {label}：3 条中文正文结果、跨文档与同页章节定位、清空、无结果、图片互链；零网络请求和浏览器错误")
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, help="保留站点、ZIP、截图与证据的空目录；默认使用系统临时目录")
    arguments = parser.parse_args()
    evidence = arguments.output_dir.expanduser().resolve() if arguments.output_dir else Path(
        tempfile.mkdtemp(prefix="doc-forge-offline-handbook-search-")).resolve()
    if evidence.exists() and (not evidence.is_dir() or any(evidence.iterdir())):
        parser.error("--output-dir 必须不存在或为空，以免覆盖已有证据")
    evidence.mkdir(parents=True, exist_ok=True)
    for name in ("logs", "screenshots", "隔离原件", "交付 同事"):
        (evidence / name).mkdir()
    print(f"证据目录：{evidence}", flush=True)
    source, built = evidence / "输入 中文示例", evidence / "原始 构建站点"
    delivery, archive, extracted = evidence / "交付 同事/中文 手册", evidence / "离线手册.zip", evidence / "ZIP 解压手册"
    report = {"started_at": datetime.now().astimezone().isoformat(), "passed": False, "query": QUERY,
              "commands": [], "deliveries": [],
              "artifacts": {"site": "交付 同事/中文 手册/index.html", "zip": "离线手册.zip",
                            "extracted": "ZIP 解压手册/index.html", "source": "隔离原件/输入 中文示例",
                            "json_report": "evidence.json", "log": "验证日志.txt"}}
    log = ["中文手册离线搜索验证", "所有截图及产物路径均相对于本证据目录，宿主绝对路径已脱敏。"]
    try:
        require(EXAMPLE.is_dir(), f"示例目录不存在：{EXAMPLE}")
        shutil.copytree(EXAMPLE, source)
        add_srcset_fixture(source)
        original_source = manifest(source)
        run_cli(["site", "build", str(source), "--out", str(built), "--title", SITE_TITLE],
                evidence, report, log)
        run_cli(["site", "bundle", str(built), "--out", str(archive)], evidence, report, log)
        report["source_unchanged"] = original_source == manifest(source)
        require(report["source_unchanged"], "正式 CLI 修改了源文档")
        original_site = manifest(built)
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(extracted)
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            executable = _find_chromium(playwright) or Path(playwright.chromium.executable_path)
            require(executable.is_file(), f"找不到已缓存的 Chromium：{executable}；脚本不会下载浏览器")
            report["browser"] = {"name": executable.name, "headless": True, "offline": True, "downloaded": False}
            browser = playwright.chromium.launch(headless=True, executable_path=str(executable))
            try:
                check_original_build(browser, built, evidence, report)
                built.rename(delivery)
                source.rename(evidence / report["artifacts"]["source"])
                report["relocation"] = {
                    "from": built.name,
                    "to": delivery.relative_to(evidence).as_posix(),
                    "source_original_missing": not source.exists(),
                    "build_original_missing": not built.exists(),
                }
                require(not source.exists() and not built.exists(), "源文档或原始构建地址没有隔离")
                report["site_manifest"] = original_site
                require(original_site == manifest(delivery) == manifest(extracted),
                        "搬移或 ZIP 解压改变了站点文件")
                for label, site in (("搬移目录", delivery), ("ZIP解压", extracted)):
                    check_delivery(browser, site, label, evidence, report)
            finally:
                browser.close()
        report["passed"] = True
    except Exception:
        report["traceback"] = traceback.format_exc()
        print(report["traceback"], file=sys.stderr)
    finally:
        report["finished_at"] = datetime.now().astimezone().isoformat()
        (evidence / "evidence.json").write_text(
            portable_text(json.dumps(report, ensure_ascii=False, indent=2), evidence) + "\n", encoding="utf-8")
        log.extend([f"验收：{'通过' if report['passed'] else '失败'}", "产物：", json.dumps(report["artifacts"], ensure_ascii=False, indent=2)])
        for record in report["deliveries"]:
            log.extend([f"{record['label']}：{'通过' if record.get('passed') else '失败'}", f"交付目录：{record['path']}",
                        f"中文结果：{json.dumps(record['results'], ensure_ascii=False)}",
                        f"章节定位：{json.dumps(record['navigations'], ensure_ascii=False)}",
                        f"网络尝试：{record['network_attempts']}；控制台错误：{record['console_errors']}；页面错误：{record['page_errors']}",
                        *[f"截图：{path}" for path in record["screenshots"]]])
        log.append(report.get("traceback", ""))
        (evidence / "验证日志.txt").write_text(portable_text("\n".join(log), evidence) + "\n", encoding="utf-8")
        print(f"{'PASS' if report['passed'] else 'FAIL'} 报告：{evidence / 'evidence.json'}")
        print(f"可打开站点：{delivery / 'index.html'}\n可分享 ZIP：{archive}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
