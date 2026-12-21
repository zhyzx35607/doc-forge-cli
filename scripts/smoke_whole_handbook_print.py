#!/usr/bin/env python3
"""用正式 CLI、缓存 Chromium 和真实 PDF 验收搬移后的整本手册打印。"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unicodedata
import zlib
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from smoke_assemble_handbook import require, snapshot
from smoke_offline_html import _find_chromium, _validate_screenshot


ROOT = Path(__file__).resolve().parents[1]
TITLE = "中文整本打印验收手册"
CHAPTER_TITLES = ("第一章：准备交付", "第二章：复核归档")
BODY_MARKERS = (
    "准备正文凭证：全部源材料与本地图片均已核对。",
    "准备末节凭证：同篇重复标题必须独立定位。",
    "纸本复核凭证：第二章正文和中文表格均完整保留。",
    "归档结束凭证：整本手册最后一段没有遗漏。",
)
SEARCH_QUERY = "纸本复核凭证"
LONG_LINE = "PRINT-LONG-LINE-START-" + "0123456789abcdefghijklmnopqrstuvwxyz" * 30 + "-PRINT-LONG-LINE-END"
CODE_TAIL = "WHOLE-HANDBOOK-CODE-TAIL-VERIFIED"
CODE = "\n".join([
    "def verify_delivery():",
    '    message = "保留中文与四个空格缩进"',
    f'    long_line = "{LONG_LINE}"',
    *[f'    print("打印分页记录 {number:03d}：逐行保留全部交付信息")' for number in range(1, 91)],
    f'    return "{CODE_TAIL}"',
]) + "\n"


def normalize(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).split())


def fixture_image() -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))

    row = b"\0" + b"\x25\x63\xeb" * 220 + b"\x05\x96\x69" * 220
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 440, 100, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(row * 100))
        + chunk(b"IEND", b"")
    )


def create_sources(source: Path) -> tuple[Path, Path]:
    first = source / "01 准备" / "准备 步骤.md"
    second = source / "02 复核" / "复核 步骤.md"
    first.parent.mkdir(parents=True)
    second.parent.mkdir(parents=True)
    image = source / "本地 图片" / "交付 图.png"
    image.parent.mkdir()
    image.write_bytes(fixture_image())
    first.write_text(
        f"# {CHAPTER_TITLES[0]}\n\n{BODY_MARKERS[0]}\n\n"
        "## 检查清单\n\n"
        "[当前准备第二节](#检查清单-1)\n\n"
        "[前往复核检查](<../02 复核/复核 步骤.md#检查清单>)\n\n"
        "![本地交付图](<../本地 图片/交付 图.png>)\n\n"
        "| 中文检查项 | 验收状态 |\n| --- | --- |\n"
        "| 中文正文、链接与图片 | 完整保留 |\n"
        "| 整本打印与离线归档 | 按顺序通过 |\n\n"
        f"```python\n{CODE}```\n\n"
        f"## 检查清单\n\n{BODY_MARKERS[1]}\n\n"
        "[返回准备首节](#检查清单)\n",
        encoding="utf-8",
    )
    second.write_text(
        f"# {CHAPTER_TITLES[1]}\n\n{BODY_MARKERS[2]}\n\n"
        "## 检查清单\n\n复核同名标题没有覆盖准备章节。\n\n"
        "[返回准备检查](<../01 准备/准备 步骤.md#检查清单>)\n\n"
        "| 归档对象 | 中文状态 |\n| --- | --- |\n| 第二章纸本 | 已核验 |\n\n"
        f"{BODY_MARKERS[3]}\n",
        encoding="utf-8",
    )
    return first, second


def verify_installation(cwd: Path, environment: dict[str, str], report: dict) -> None:
    command = [
        sys.executable, "-c",
        "import importlib.metadata,json;from pathlib import Path;import doc_forge;"
        "distribution=importlib.metadata.distribution('doc-forge-cli');"
        "print(json.dumps({'module':str(Path(doc_forge.__file__).resolve()),"
        "'installed_module':str(Path(distribution.locate_file('doc_forge/__init__.py')).resolve()),"
        "'direct_url':json.loads(distribution.read_text('direct_url.json') or '{}')}))",
    ]
    installation = {"command": command, "cwd": str(cwd)}
    report["installation"] = installation
    result = subprocess.run(
        command, cwd=cwd, env=environment, capture_output=True, text=True,
        encoding="utf-8", stdin=subprocess.DEVNULL, timeout=30,
    )
    installation.update(returncode=result.returncode, stdout=result.stdout, stderr=result.stderr)
    require(result.returncode == 0, f"无法验证已安装的 doc-forge：{result.stderr}")
    installation.update(json.loads(result.stdout))
    require(installation["module"] == installation["installed_module"], "导入的 doc-forge 与已安装发行包不一致")
    require(not Path(installation["module"]).is_relative_to(ROOT / "doc_forge"), "拒绝直接从仓库源码导入 doc-forge")
    require(not installation["direct_url"].get("dir_info", {}).get("editable", False), "需要非 editable 安装")


def run_cli(arguments: list[str], cwd: Path, environment: dict[str, str], evidence: Path, report: dict) -> None:
    command = [sys.executable, "-m", "doc_forge", *arguments]
    print(f"执行命令：{' '.join(command)}", flush=True)
    record = {"command": command, "cwd": str(cwd)}
    report["commands"].append(record)
    try:
        result = subprocess.run(
            command, cwd=cwd, env=environment, capture_output=True, text=True,
            encoding="utf-8", stdin=subprocess.DEVNULL, timeout=120,
        )
    except subprocess.TimeoutExpired as error:
        record["timed_out"] = True
        raise RuntimeError("正式 CLI 构建超过 120 秒") from error
    record.update(returncode=result.returncode, stdout=result.stdout, stderr=result.stderr)
    (evidence / f"cli-{len(report['commands'])}.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    require(result.returncode == 0, f"正式 CLI 构建失败：{result.stdout}\n{result.stderr}")


def save_screenshot(page, evidence: Path, name: str, report: dict) -> None:
    destination = evidence / "截图" / f"{name}.png"
    destination.parent.mkdir(exist_ok=True)
    page.screenshot(path=str(destination), full_page=True, animations="disabled")
    dimensions = _validate_screenshot(destination)
    report["screenshots"].append({"path": destination.relative_to(evidence).as_posix(), "size": dimensions})


def jump(page, label: str, target: str, report: dict) -> None:
    link = page.get_by_role("link", name=label, exact=True)
    href = link.get_attribute("href") or ""
    parsed = urlsplit(href)
    require(not (parsed.scheme or parsed.netloc or parsed.path or parsed.query), f"打印互链不是同页锚点：{href}")
    require(unquote(parsed.fragment) == target, f"打印互链未定位正确章节：{label} -> {href}")
    link.click()
    require(unquote(urlsplit(page.url).fragment) == target, f"实际点击没有跳到 {target}")
    matched = page.locator(":target")
    require(matched.count() == 1 and matched.get_attribute("id") == target, f"跳转目标不唯一：{target}")
    require(matched.is_visible(), f"跳转后目标不可见：{target}")
    report["jumps"].append({"label": label, "href": href, "target": target})


def check_reading(page, bundle: Path, kind: str, evidence: Path, report: dict) -> None:
    from playwright.sync_api import expect

    page.goto((bundle / "index.html").as_uri(), wait_until="load")
    require(page.evaluate("navigator.onLine") is False, "浏览器没有断网")
    if kind == "site":
        first_link = page.locator("nav.tree").get_by_role("link", name=CHAPTER_TITLES[0], exact=True)
    else:
        first_link = page.locator('nav[aria-label="文档目录"] a').first
        expect(first_link).to_have_text("准备 步骤")
    first_link.click()
    expect(page.locator("article h1")).to_contain_text(CHAPTER_TITLES[0])
    first_url = page.url
    page.get_by_role("link", name="前往复核检查", exact=True).click()
    expect(page.locator("article h1")).to_contain_text(CHAPTER_TITLES[1])
    require(unquote(urlsplit(page.url).fragment) == "检查清单", "普通阅读跨章链接没有保留中文锚点")
    second_url = page.url
    page.get_by_role("link", name="返回准备检查", exact=True).click()
    expect(page.locator("article h1")).to_contain_text(CHAPTER_TITLES[0])
    report["normal_navigation"] = [first_url, second_url, page.url]
    if kind == "site":
        page.locator("#site-search").fill(SEARCH_QUERY)
        results = page.locator("#search-results a.search-result")
        expect(results).to_have_count(1)
        expect(results.first).to_contain_text(SEARCH_QUERY)
        search_href = results.first.get_attribute("href")
        results.first.click()
        expect(page.locator("article h1")).to_contain_text(CHAPTER_TITLES[1])
        expect(page.locator(":target")).to_be_visible()
        report["chinese_search"] = {"query": SEARCH_QUERY, "href": search_href, "offline": True}
        page.locator("#site-search").fill("整本验收不存在的检索词九八七六五")
        expect(page.locator("#search-results a.search-result")).to_have_count(0)
        page.locator("#search-close").click()
    save_screenshot(page, evidence, f"{kind}-正常阅读", report)
    action = page.get_by_role("link", name="打印整本手册", exact=True)
    require(action.count() == 1, "阅读页没有唯一的整本打印入口")
    expected = bundle / "print.html"
    require(Path(unquote(urlsplit(urljoin(page.url, action.get_attribute("href") or "")).path)).resolve() == expected,
            "嵌套阅读页的整本打印入口没有指向站点根目录")
    action.click()
    require(Path(unquote(urlsplit(page.url).path)).resolve() == expected, "没有实际点击进入根目录 print.html")
    report["print_entry_clicked"] = True


def check_pdf(path: Path, evidence: Path, report: dict) -> None:
    from pypdf import PdfReader

    pdf = PdfReader(path)
    pages = [normalize(pdf_page.extract_text() or "") for pdf_page in pdf.pages]
    printed = "".join(pages)
    require(len(pages) >= 3, "长代码和独立章节没有生成真实的多页 PDF")
    positions = [printed.find(normalize(marker)) for marker in BODY_MARKERS]
    require(all(position >= 0 for position in positions), f"PDF 丢失中文正文：{positions}")
    require(positions == sorted(positions), "PDF 正文没有保留章节顺序")
    require(LONG_LINE in printed, "PDF 的完整超长代码行被横向裁切或遗漏")
    require(CODE_TAIL in printed, "PDF 丢失长代码尾部")
    require("中文正文、链接与图片" in printed and "第二章纸本" in printed, "PDF 丢失中文表格")
    second_page = next(index for index, text in enumerate(pages) if normalize(BODY_MARKERS[2]) in text)
    code_page = next(index for index, text in enumerate(pages) if CODE_TAIL in text)
    require(second_page > code_page, "PDF 的第二章没有在完整长代码后另起一页")
    require(pages[second_page].startswith(normalize(CHAPTER_TITLES[1])), "第二章没有从新打印页起始位置开始")
    image_dimensions = []
    for pdf_page in pdf.pages:
        resources = pdf_page.get("/Resources", {}).get_object()
        objects = resources.get("/XObject", {})
        objects = objects.get_object() if hasattr(objects, "get_object") else objects
        for reference in objects.values():
            item = reference.get_object()
            if item.get("/Subtype") == "/Image":
                image_dimensions.append([int(item["/Width"]), int(item["/Height"])])
    require([440, 100] in image_dimensions, "真实 PDF 没有保留本地图片对象")
    report["pdf"] = {
        "path": path.relative_to(evidence).as_posix(), "page_count": len(pages),
        "body_marker_positions": positions, "long_line_complete": True, "code_tail_present": True,
        "second_chapter_page": second_page + 1, "code_tail_page": code_page + 1,
        "image_dimensions": image_dimensions,
    }


def check_print(page, bundle: Path, kind: str, evidence: Path, report: dict) -> None:
    from playwright.sync_api import expect

    require(page.title() == TITLE, "整本打印页标题没有保留")
    require(page.locator("html").get_attribute("lang") == "zh-CN", "整本打印页没有中文语言标记")
    chapters = page.locator(".manual-chapter")
    expect(chapters).to_have_count(2)
    for index, title in enumerate(CHAPTER_TITLES):
        expect(chapters.nth(index).locator("h1")).to_contain_text(title)
    all_ids = page.locator("[id]").evaluate_all("elements => elements.map(element => element.id)")
    require(all(all_ids) and len(all_ids) == len(set(all_ids)), "整本打印页存在重复 ID")
    first_targets = chapters.nth(0).locator("h2").evaluate_all("elements => elements.map(element => element.id)")
    second_target = chapters.nth(1).locator("h2").get_attribute("id") or ""
    require(len(first_targets) == 2 and len(set([*first_targets, second_target])) == 3,
            "同篇与跨篇的重复标题没有独立锚点")
    unresolved = page.locator('a[href^="#"]').evaluate_all(
        """elements => elements.map(element => element.getAttribute('href')).filter(href => {
            try { return !document.getElementById(decodeURIComponent(href.slice(1))); }
            catch (error) { return true; }
        })""",
    )
    require(not unresolved, f"打印目录或自链接存在无效锚点：{unresolved}")
    for label, target in (
        ("当前准备第二节", first_targets[1]), ("返回准备首节", first_targets[0]),
        ("前往复核检查", second_target), ("返回准备检查", first_targets[0]),
    ):
        jump(page, label, target, report)
    body = page.locator("article").inner_text()
    positions = [body.index(marker) for marker in BODY_MARKERS]
    require(positions == sorted(positions), "整本正文顺序发生变化")
    require(page.locator("pre code").all_text_contents() == [CODE], "整本页面修改或截断了源代码")
    image = page.get_by_role("img", name="本地交付图", exact=True)
    expect(image).to_have_js_property("complete", True)
    expect(image).to_have_js_property("naturalWidth", 440)
    expect(image).to_have_js_property("naturalHeight", 100)
    require(image.evaluate("image => image.getBoundingClientRect().width > 0"), "本地图片没有显示")
    report["image_decoded"] = {"width": 440, "height": 100, "src": image.get_attribute("src")}
    report["all_ids"] = all_ids
    page.evaluate("window.scrollTo(0, 0)")
    save_screenshot(page, evidence, f"{kind}-整本屏幕", report)
    page.emulate_media(media="print")
    page.set_viewport_size({"width": 794, "height": 1123})
    actions = page.locator(".manual-actions")
    require(actions.count() > 0, "打印页缺少可隐藏的操作区")
    require(actions.evaluate_all("elements => elements.every(element => getComputedStyle(element).display === 'none')"),
            "打印介质没有隐藏操作控件")
    require(chapters.nth(1).evaluate("element => getComputedStyle(element).breakBefore") == "page",
            "打印样式没有让后续章节另起一页")
    styles = page.locator("pre, pre code").evaluate_all(
        """elements => elements.map(element => ({
            white_space: getComputedStyle(element).whiteSpace,
            overflow_wrap: getComputedStyle(element).overflowWrap
        }))""",
    )
    require(all(style["white_space"] == "pre-wrap" and style["overflow_wrap"] == "anywhere" for style in styles),
            f"长代码没有使用打印换行样式：{styles}")
    overflowing = page.locator("article, pre, table").evaluate_all(
        """elements => elements.filter(element => element.scrollWidth > element.clientWidth + 1)
            .map(element => ({tag: element.tagName, width: element.clientWidth, scroll: element.scrollWidth}))""",
    )
    require(not overflowing, f"打印长代码或表格仍横向裁切：{overflowing}")
    require(page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "打印布局超出纸张宽度")
    save_screenshot(page, evidence, f"{kind}-打印介质", report)
    pdf_path = evidence / f"{kind}-整本手册.pdf"
    page.pdf(path=str(pdf_path), format="A4", print_background=True, prefer_css_page_size=True)
    check_pdf(pdf_path, evidence, report)
    report["print_actions_hidden"] = True
    report["print_horizontal_overflow"] = overflowing
    page.emulate_media(media="screen")
    return_link = page.get_by_role("link", name="返回手册", exact=True)
    expect(return_link).to_be_visible()
    return_link.click()
    require(Path(unquote(urlsplit(page.url).path)).resolve() == bundle / "index.html", "返回手册没有回到本地首页")
    report["return_to_manual_clicked"] = True


def check_browser(bundles: dict[str, Path], evidence: Path, report: dict) -> None:
    try:
        from playwright.sync_api import sync_playwright
        from pypdf import PdfReader
    except ImportError as error:
        raise RuntimeError("请预先安装 Playwright 与 pypdf；此脚本不会安装依赖或下载 Chromium。") from error

    require(PdfReader is not None, "pypdf 不可用")
    with sync_playwright() as playwright:
        executable = _find_chromium(playwright) or Path(playwright.chromium.executable_path)
        browser = playwright.chromium.launch(headless=True, executable_path=str(executable))
        report["chromium"] = {"executable": str(executable), "version": browser.version}
        try:
            for kind, bundle in bundles.items():
                record = {
                    "requests": [], "network_attempts": [], "outside_bundle_requests": [],
                    "request_failures": [], "console_errors": [], "page_errors": [],
                    "screenshots": [], "jumps": [],
                }
                report["exports"][kind] = record
                context = browser.new_context(
                    offline=True, service_workers="block", viewport={"width": 1200, "height": 900},
                )

                def route_request(route) -> None:
                    parsed = urlsplit(route.request.url)
                    if parsed.scheme.lower() not in {"file", "data"}:
                        record["network_attempts"].append(route.request.url)
                        route.abort()
                    elif parsed.scheme.lower() == "file" and not Path(unquote(parsed.path)).resolve().is_relative_to(bundle):
                        record["outside_bundle_requests"].append(route.request.url)
                        route.abort()
                    else:
                        route.continue_()

                context.route("**/*", route_request)
                context.on("request", lambda request: record["requests"].append(request.url))
                context.on("requestfailed", lambda request: record["request_failures"].append(
                    {"url": request.url, "failure": request.failure},
                ))
                page = context.new_page()
                page.set_default_timeout(10_000)
                page.on("console", lambda message: record["console_errors"].append(message.text)
                        if message.type == "error" else None)
                page.on("pageerror", lambda error: record["page_errors"].append(str(error)))
                try:
                    check_reading(page, bundle, kind, evidence, record)
                    check_print(page, bundle, kind, evidence, record)
                finally:
                    context.close()
                nonlocal_requests = [url for url in record["requests"] if urlsplit(url).scheme not in {"file", "data"}]
                require(not nonlocal_requests, f"离线页面尝试了非本地请求：{nonlocal_requests}")
                for category in (
                    "network_attempts", "outside_bundle_requests", "request_failures", "console_errors", "page_errors",
                ):
                    require(not record[category], f"{kind} 离线浏览出现 {category}：{record[category]}")
                print(f"PASS {kind}：搬移、中文互链、完整打印、{record['pdf']['page_count']} 页真实 PDF 与零网络错误", flush=True)
        finally:
            browser.close()


def smoke(work: Path, evidence: Path, report: dict) -> None:
    source = work / "原始 中文源文档"
    first, second = create_sources(source)
    original = snapshot(source)
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    environment.pop("PYTHONHOME", None)
    cache = work / "cache"
    cache.mkdir()
    for variable in ("TMPDIR", "TEMP", "TMP", "XDG_CACHE_HOME", "PIP_CACHE_DIR", "UV_CACHE_DIR"):
        destination = cache / variable.lower()
        destination.mkdir()
        environment[variable] = str(destination)
    environment.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    verify_installation(work, environment, report)
    generated = {"site": work / "原始 阅读站", "html-bundle": work / "原始 HTML文档包"}
    run_cli(["site", "build", str(source), "--out", str(generated["site"]), "--title", TITLE], work, environment, evidence, report)
    run_cli(["html", str(first), str(second), "--bundle", "--toc", "--out", str(generated["html-bundle"]),
             "--title", TITLE], work, environment, evidence, report)
    require(snapshot(source) == original, "构建改变了 Markdown 源文件或本地图片")
    moved = evidence / "搬移 交付"
    moved.mkdir()
    bundles = {}
    manifests = {}
    for kind, output in generated.items():
        require((output / "index.html").is_file() and (output / "print.html").is_file(), f"{kind} 没有生成完整页面")
        manifests[kind] = snapshot(output)
        destination = moved / kind
        output.rename(destination)
        require(snapshot(destination) == manifests[kind], f"搬移改变了 {kind} 产物")
        bundles[kind] = destination
    isolated = evidence / "已隔离 输入"
    isolated.mkdir()
    source.rename(isolated / source.name)
    require(not source.exists() and all(not output.exists() for output in generated.values()), "旧源路径或构建路径仍然存在")
    report["source_manifest"] = original
    report["bundle_manifests"] = manifests
    report["original_paths_isolated"] = True
    report["bundles"] = {kind: bundle.relative_to(evidence).as_posix() for kind, bundle in bundles.items()}
    check_browser(bundles, evidence, report)
    for kind, bundle in bundles.items():
        require(snapshot(bundle) == manifests[kind], f"浏览与打印改变了 {kind} 的交付文件")


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).expanduser().resolve()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=temporary_root / "whole-handbook-print",
                        help="保存搬移产物、隔离 fixture、截图、PDF 和 JSON；必须为尚不存在的目录。")
    arguments = parser.parse_args()
    retained = arguments.output_dir.expanduser().resolve()
    if retained.exists():
        parser.error("--output-dir 必须为尚不存在的目录；拒绝复用旧成功证据。")
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="doc-forge-whole-handbook-", dir=temporary_root) as temporary:
        work = Path(temporary)
        evidence = work / "验收 记录"
        evidence.mkdir()
        report = {"passed": False, "commands": [], "exports": {}}
        verified = False
        try:
            smoke(work, evidence, report)
        except Exception as error:
            report["error"] = f"{type(error).__name__}: {error}"
            print(f"FAIL 整本手册打印：{report['error']}", file=sys.stderr, flush=True)
        else:
            verified = True
        (evidence / "verification.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        shutil.copytree(evidence, retained)
        if verified:
            report["passed"] = True
            pending = retained / ".verification.json.tmp"
            pending.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
            )
            pending.replace(retained / "verification.json")
        print(f"搬移产物、截图、PDF 与验收报告：{retained}", flush=True)
        return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
