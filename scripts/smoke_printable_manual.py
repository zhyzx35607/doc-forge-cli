#!/usr/bin/env python3
"""使用已安装的 doc-forge 和缓存 Chromium 验收离线可打印手册。"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from smoke_offline_html import _find_chromium, _validate_screenshot


CONFIG_TITLE = "配置中的可打印手册"
MANUAL_TITLE = "中文 离线打印手册"
EXPLICIT_TITLE = "显式文件顺序"
EXTERNAL_URL = "https://example.org/guide?q=1&lang=zh#part"
CODE = (
    'def render_manual():\n'
    '    message = "保留四个空格"\n'
    '    if message:\n'
    '        print(message)\n'
    '\n'
    f'    long_line = "{"0123456789abcdefghijklmnopqrstuvwxyz" * 20}"\n'
    '    return message\n'
)
TEXT_CODE = "  两个空格\n      六个空格\n结束\n"
BODY_MARKERS = (
    "参考起始：目录顺序应先出现这篇文档。",
    "参考首节：不会被其他同名标题覆盖。",
    "参考深层：多级目录仍可定位。",
    "参考第二节：同文档的重名标题也必须独立。",
    "参考结尾：本文所有内容都应保留。",
    "介绍起始：此文档应按配置排在参考之后。",
    "介绍首节：跨文档链接必须指向本篇的重复章节。",
    "介绍深层：中文路径与空格不影响跳转。",
    "介绍结尾：手册末尾正文没有丢失。",
)
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
)


def _find_cli() -> Path:
    sibling = Path(sys.executable).parent / "doc-forge"
    if sibling.is_file() and os.access(sibling, os.X_OK):
        return sibling.absolute()
    executable = shutil.which("doc-forge")
    if executable is None:
        raise RuntimeError(
            "找不到已安装的 doc-forge 命令。请先在当前 Python 环境安装项目；"
            "此脚本不会使用 python -m 代替正式入口，也不会安装依赖。"
        )
    return Path(executable).absolute()


def _fixtures(root: Path) -> tuple[Path, Path, Path]:
    source = Path(tempfile.mkdtemp(prefix="输入 手册-", dir=root))
    reference = source / "章节 乙" / "参考 说明.md"
    introduction = source / "开始 使用.md"
    assets = source / "本地 图片"
    reference.parent.mkdir()
    assets.mkdir()
    (source / "doc-forge.toml").write_text(
        f'title = "{CONFIG_TITLE}"\n'
        'nav_order = ["章节 乙/参考 说明.md", "开始 使用.md"]\n',
        encoding="utf-8",
    )
    (assets / "验收 像素.png").write_bytes(PNG)
    (assets / "交付 流程.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="440" height="100" '
        'viewBox="0 0 440 100"><rect width="440" height="100" rx="12" '
        'fill="#eaf1fa"/><path d="M50 50H390" stroke="#1556a3" stroke-width="6"/>'
        '<circle cx="70" cy="50" r="18" fill="#1556a3"/>'
        '<circle cx="220" cy="50" r="18" fill="#3e8293"/>'
        '<circle cx="370" cy="50" r="18" fill="#23754b"/></svg>\n',
        encoding="utf-8",
    )
    reference.write_text(
        f"# 共用标题\n\n{BODY_MARKERS[0]}\n\n"
        f"## 重复章节\n\n{BODY_MARKERS[1]}\n\n"
        f"```python\n{CODE}```\n\n"
        f"### 深层说明\n\n{BODY_MARKERS[2]}\n\n"
        f"![本地流程图]({quote('../本地 图片/交付 流程.svg')})\n\n"
        f"[跨文档重复章节]({quote('../开始 使用.md')}#{quote('重复章节')})\n\n"
        f"[前往另一文档开头]({quote('../开始 使用.md')})\n\n"
        f"[当前文档第二节](#{quote('重复章节-1')})\n\n"
        f"[外部参考]({EXTERNAL_URL})\n\n"
        f"## 重复章节\n\n{BODY_MARKERS[3]}\n\n"
        "| 检查项 | 状态 |\n| --- | --- |\n| 可打印手册 | 完整保留 |\n\n"
        f"[返回当前首节](#{quote('重复章节')})\n\n{BODY_MARKERS[4]}\n",
        encoding="utf-8",
    )
    introduction.write_text(
        f"# 共用标题\n\n{BODY_MARKERS[5]}\n\n"
        f"## 重复章节\n\n{BODY_MARKERS[6]}\n\n"
        "- 无序项目完整保留\n- 第二个无序项目\n\n"
        "1. 按顺序阅读\n2. 离线打印\n\n"
        f"```text\n{TEXT_CODE}```\n\n"
        f"### 深层说明\n\n{BODY_MARKERS[7]}\n\n"
        f"![本地像素图]({quote('本地 图片/验收 像素.png')})\n\n"
        f"[返回参考深层说明]({quote('章节 乙/参考 说明.md')}#{quote('深层说明')})\n\n"
        f"[当前介绍章节](#{quote('重复章节')})\n\n{BODY_MARKERS[8]}\n",
        encoding="utf-8",
    )
    return source, reference, introduction


def _snapshot(source: Path) -> dict[str, bytes]:
    return {
        path.relative_to(source).as_posix(): path.read_bytes()
        for path in sorted(source.rglob("*")) if path.is_file()
    }


def _run(command: list[str], cwd: Path, log: Path, commands: list[dict]) -> str:
    print(f"$ {shlex.join(command)}", flush=True)
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    process = subprocess.Popen(
        command, cwd=cwd, env=environment, text=True, encoding="utf-8",
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    timed_out = False
    try:
        stdout, stderr = process.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.kill()
        stdout, stderr = process.communicate()
    record = {
        "command": command, "cwd": str(cwd), "returncode": process.returncode,
        "stdout": stdout, "stderr": stderr, "timed_out": timed_out,
    }
    commands.append(record)
    log.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if stdout:
        print(stdout, end="", flush=True)
    if stderr:
        print(stderr, end="", file=sys.stderr, flush=True)
    if timed_out:
        raise RuntimeError(f"命令超时；退出码与完整输出见 {log}")
    if process.returncode:
        raise RuntimeError(f"命令退出码为 {process.returncode}；完整输出见 {log}")
    return stdout


def _verify_installation(executable: Path, cwd: Path, root: Path, report: dict) -> None:
    if executable.parent.resolve() != Path(sys.executable).parent.resolve():
        raise RuntimeError("请使用已安装 doc-forge 的同一 Python 环境执行验收脚本。")
    command = [
        sys.executable, "-c",
        "import importlib.metadata,json;from pathlib import Path;import doc_forge;"
        "distribution=importlib.metadata.distribution('doc-forge-cli');"
        "print(json.dumps({'module':str(Path(doc_forge.__file__).resolve()),"
        "'installed_module':str(Path(distribution.locate_file('doc_forge/__init__.py')).resolve()),"
        "'direct_url':json.loads(distribution.read_text('direct_url.json') or '{}')}))",
    ]
    installation = json.loads(_run(command, cwd, root / "installation.log", report["commands"]))
    report["installation"] = installation
    assert installation["module"] == installation["installed_module"], "CLI 环境导入的是源码而非已安装包"
    assert not installation["direct_url"].get("dir_info", {}).get("editable", False), "需要非 editable 安装"


def _export(
    executable: Path, arguments: list[str], output: Path, cwd: Path, log: Path,
    commands: list[dict],
) -> None:
    command = [str(executable), "html", *arguments, "--out", str(output)]
    _run(command, cwd, log, commands)
    assert output.is_file(), f"未生成 HTML：{output}"


def _jump(page, link, target: str) -> dict:
    href = link.get_attribute("href") or ""
    parsed = urlsplit(href)
    assert not (parsed.scheme or parsed.netloc or parsed.path or parsed.query), href
    assert unquote(parsed.fragment) == target, f"链接目标不正确：{href}，应为 {target}"
    link.click()
    assert unquote(page.evaluate("location.hash")) == f"#{target}"
    matched = page.locator(":target")
    assert matched.count() == 1 and matched.get_attribute("id") == target
    assert matched.is_visible(), f"跳转目标不可见：{target}"
    return {"href": href, "target": target, "visible": True}


def _browser_check(root: Path, report: dict) -> None:
    try:
        from playwright.sync_api import sync_playwright
        from pypdf import PdfReader
    except ImportError as error:
        raise RuntimeError("需要已安装的 Playwright 和 pypdf Python 包；此脚本不会下载依赖或浏览器。") from error

    evidence = {
        "requests": [], "http_requests": [], "non_local_requests": [],
        "request_failures": [], "console_errors": [], "page_errors": [], "jumps": [],
    }
    report["browser"] = evidence
    with sync_playwright() as playwright:
        executable = _find_chromium(playwright)
        launch_options = {"headless": True}
        if executable is not None:
            launch_options["executable_path"] = str(executable)
        browser = playwright.chromium.launch(**launch_options)
        try:
            evidence["version"] = browser.version
            evidence["executable"] = str(executable or playwright.chromium.executable_path)
            context = browser.new_context(
                viewport={"width": 1200, "height": 900}, offline=True,
                service_workers="block", device_scale_factor=1,
            )

            def route_request(route) -> None:
                if urlsplit(route.request.url).scheme.lower() in {"http", "https"}:
                    evidence["http_requests"].append(route.request.url)
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", route_request)
            context.on("request", lambda request: evidence["requests"].append(request.url))
            context.on(
                "requestfailed",
                lambda request: evidence["request_failures"].append(
                    {"url": request.url, "failure": request.failure}
                ),
            )
            page = context.new_page()
            page.set_default_timeout(10_000)
            page.on(
                "console", lambda message: evidence["console_errors"].append(message.text)
                if message.type == "error" else None,
            )
            page.on("pageerror", lambda error: evidence["page_errors"].append(str(error)))
            for filename, title, first_marker in (
                ("config-title.html", CONFIG_TITLE, BODY_MARKERS[0]),
                ("explicit-inputs.html", EXPLICIT_TITLE, BODY_MARKERS[5]),
            ):
                page.goto((root / filename).as_uri(), wait_until="load")
                assert page.title() == title, f"{filename} 未采用正确标题"
                paragraphs = page.locator("article p").all_text_contents()
                assert paragraphs[0] == first_marker, f"{filename} 未保留输入发布顺序"

            page.goto((root / "manual.html").as_uri(), wait_until="load")
            assert page.evaluate("navigator.onLine") is False, "浏览器上下文没有断网"
            evidence["offline"] = True
            assert page.title() == MANUAL_TITLE, "--title 未覆盖配置标题"
            assert page.locator("html").get_attribute("lang") == "zh-CN"
            assert page.locator("nav").count() == 1
            headings = page.locator("article h1, article h2, article h3, article h4, article h5, article h6")
            heading_data = headings.evaluate_all(
                """elements => elements.map(element => ({
                    id: element.id, tag: element.tagName,
                    text: Array.from(element.childNodes)
                        .filter(child => !(child.nodeType === 1 && child.matches('.heading-anchor')))
                        .map(child => child.textContent).join('').trim()
                }))"""
            )
            assert [heading["text"] for heading in heading_data] == [
                "共用标题", "重复章节", "深层说明", "重复章节", "共用标题", "重复章节", "深层说明",
            ], "正文标题或配置顺序不完整"
            assert [heading["tag"] for heading in heading_data] == [
                "H1", "H2", "H3", "H2", "H1", "H2", "H3",
            ]
            heading_ids = [heading["id"] for heading in heading_data]
            all_ids = page.locator("[id]").evaluate_all("elements => elements.map(element => element.id)")
            assert all(heading_ids) and len(all_ids) == len(set(all_ids)), "标题或文档 ID 不唯一"
            toc = page.locator("nav a")
            assert toc.count() == len(heading_ids), "目录没有覆盖全部正文标题"
            assert toc.all_text_contents() == [heading["text"] for heading in heading_data]
            depths = toc.evaluate_all(
                """elements => elements.map(element => {
                    let depth = 0;
                    for (let ancestor = element.parentElement;
                         ancestor && ancestor.tagName !== 'NAV'; ancestor = ancestor.parentElement) {
                        if (ancestor.matches('ul, ol')) depth += 1;
                    }
                    return depth;
                })"""
            )
            assert depths == [1, 2, 3, 2, 1, 2, 3], "目录没有保留标题层级"
            for index, target in enumerate(heading_ids):
                evidence["jumps"].append(_jump(page, toc.nth(index), target))
            evidence["headings"] = heading_data
            evidence["toc_depths"] = depths

            body = page.locator("article").inner_text()
            positions = [body.index(marker) for marker in BODY_MARKERS]
            assert positions == sorted(positions), "正文顺序与配置不符"
            assert all(body.count(marker) == 1 for marker in BODY_MARKERS), "正文有缺失或重复"
            assert page.locator("article ul li").all_text_contents() == [
                "无序项目完整保留", "第二个无序项目",
            ]
            assert page.locator("article ol li").all_text_contents() == ["按顺序阅读", "离线打印"]
            assert page.locator("article th").all_text_contents() == ["检查项", "状态"]
            assert page.locator("article td").all_text_contents() == ["可打印手册", "完整保留"]
            assert page.locator("article pre code").all_text_contents() == [CODE, TEXT_CODE], "代码缩进或长行被修改"
            external = page.get_by_role("link", name="外部参考（外部链接）", exact=True)
            assert external.count() == 1
            assert external.get_attribute("href") == EXTERNAL_URL
            assert set((external.get_attribute("rel") or "").split()) == {"noopener", "noreferrer"}
            assert external.locator(".external-note").is_visible()
            evidence["external_link"] = {
                "href": external.get_attribute("href"), "rel": external.get_attribute("rel"),
                "screen_note_visible": True, "clicked": False,
            }
            images = page.locator("article img")
            assert images.count() == 2
            for index in range(images.count()):
                image = images.nth(index)
                assert (image.get_attribute("src") or "").startswith("data:image/")
                assert image.evaluate("element => element.complete && element.naturalWidth > 0")
            assert page.locator("script, [onerror], [onload], link[rel='stylesheet']").count() == 0
            policy = page.locator("meta[http-equiv='Content-Security-Policy']").get_attribute("content")
            assert "script-src 'none'" in (policy or "")

            for label, target in (
                ("跨文档重复章节", heading_ids[5]),
                ("当前文档第二节", heading_ids[3]),
                ("返回当前首节", heading_ids[1]),
                ("返回参考深层说明", heading_ids[2]),
                ("当前介绍章节", heading_ids[5]),
            ):
                evidence["jumps"].append(
                    _jump(page, page.get_by_role("link", name=label, exact=True), target)
                )
            document_link = page.get_by_role("link", name="前往另一文档开头", exact=True)
            document_target = unquote(urlsplit(document_link.get_attribute("href") or "").fragment)
            assert document_target, "跨文档无片段链接未重写"
            evidence["jumps"].append(_jump(page, document_link, document_target))
            assert BODY_MARKERS[5] in page.locator(":target").inner_text()
            anchors = page.locator("article .heading-anchor")
            assert anchors.count() == len(heading_ids)
            evidence["jumps"].append(_jump(page, anchors.nth(5), heading_ids[5]))
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(root / "screen.png"), full_page=True, animations="disabled")
            evidence["screen_dimensions"] = _validate_screenshot(root / "screen.png")
            print("PASS 标题配置、目录层级、重复标题、跨文档链接、完整正文与内嵌图片", flush=True)

            page.emulate_media(media="print")
            assert page.evaluate("matchMedia('print').matches") is True
            assert page.locator("nav").is_visible(), "打印时不应隐藏可点击目录"
            assert anchors.evaluate_all(
                "elements => elements.every(element => getComputedStyle(element).display === 'none')"
            ), "打印时应隐藏正文标题的自链接符号"
            code_styles = page.locator("article pre, article pre code").evaluate_all(
                """elements => elements.map(element => ({
                    white_space: getComputedStyle(element).whiteSpace,
                    overflow_wrap: getComputedStyle(element).overflowWrap,
                    width: element.clientWidth, scroll_width: element.scrollWidth
                }))"""
            )
            assert all(style["white_space"] == "pre-wrap" for style in code_styles), code_styles
            assert all(style["overflow_wrap"] == "anywhere" for style in code_styles), code_styles
            assert page.locator("article pre").evaluate_all(
                "elements => elements.every(element => element.scrollWidth <= element.clientWidth + 1)"
            ), "打印长代码仍需横向滚动"
            assert page.locator("article pre code").all_text_contents() == [CODE, TEXT_CODE]
            assert external.get_attribute("href") == EXTERNAL_URL
            assert external.locator(".external-note").is_visible(), "打印时丢失外部链接提示"
            evidence["external_link"]["print_note_visible"] = True
            for index in (1, 5):
                evidence["jumps"].append(_jump(page, toc.nth(index), heading_ids[index]))
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(root / "print.png"), full_page=True, animations="disabled")
            evidence["print_dimensions"] = _validate_screenshot(root / "print.png")
            evidence["print_code_styles"] = code_styles
            evidence["print_toc_clickable"] = True
            pdf_path = root / "print.pdf"
            page.pdf(path=str(pdf_path), format="A4", print_background=True, prefer_css_page_size=True)
            pdf = PdfReader(pdf_path)
            assert len(pdf.pages) >= 2, "实际浏览器打印没有生成多页 PDF"
            printed_text = "".join(
                unicodedata.normalize(
                    "NFKC", "\n".join(pdf_page.extract_text() for pdf_page in pdf.pages)
                ).split()
            )
            for marker in BODY_MARKERS:
                assert "".join(unicodedata.normalize("NFKC", marker).split()) in printed_text, (
                    f"实际 PDF 丢失正文：{marker}"
                )
            long_line = "0123456789abcdefghijklmnopqrstuvwxyz" * 20
            assert long_line in printed_text, "实际 PDF 的长代码行被裁切或丢失"
            assert "外部参考(外部链接)" in printed_text, "实际 PDF 丢失外部链接中文提示"
            evidence["external_link"]["pdf_note_present"] = True
            evidence["pdf"] = {
                "page_count": len(pdf.pages), "body_markers_present": len(BODY_MARKERS),
                "long_code_present": True, "path": str(pdf_path),
            }
            evidence["non_local_requests"] = [
                url for url in evidence["requests"] if urlsplit(url).scheme.lower() not in {"file", "data"}
            ]
            for category in (
                "http_requests", "non_local_requests", "request_failures", "console_errors", "page_errors",
            ):
                assert not evidence[category], f"离线浏览器出现 {category}：{evidence[category]}"
            print("PASS 打印目录可点击、标题自链接隐藏、代码精确保留并换行，零网络请求与浏览器错误", flush=True)
            print("PASS 外链查询参数与片段原样保留、安全 rel、屏幕与打印及 PDF 的中文提示；未访问外站", flush=True)
            print(
                f"PASS Chromium {browser.version} 真实离线浏览：{len(evidence['jumps'])} 次跳转，"
                f"A4 PDF {len(pdf.pages)} 页、{len(BODY_MARKERS)} 段中文与完整长代码",
                flush=True,
            )
        finally:
            browser.close()


def main() -> int:
    source_root = Path(__file__).resolve().parents[1]
    root = (
        Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).expanduser().resolve()
        / "doc-forge-printable-manual"
    )
    if root.is_relative_to(source_root):
        raise RuntimeError("请将 TMPDIR 设置到源码目录外；CLI 必须从源码目录外验收。")
    root.mkdir(parents=True, exist_ok=True)
    report = {"started_utc": datetime.now(timezone.utc).isoformat(), "status": "running", "commands": []}
    source = None
    original = None
    try:
        executable = _find_cli()
        report["cli_executable"] = str(executable)
        source, reference, introduction = _fixtures(root)
        original = _snapshot(source)
        report["source_directory"] = str(source)
        report["source_sha256"] = {
            name: hashlib.sha256(content).hexdigest() for name, content in original.items()
        }
        cwd = Path(tempfile.mkdtemp(prefix="命令 工作目录-", dir=root))
        report["command_working_directory"] = str(cwd)
        _verify_installation(executable, cwd, root, report)
        _export(
            executable, [str(source), "--toc"], root / "config-title.html", cwd,
            root / "config-title.log", report["commands"],
        )
        _export(
            executable, [str(source), "--title", MANUAL_TITLE, "--toc"], root / "manual.html", cwd,
            root / "manual.log", report["commands"],
        )
        _export(
            executable, [str(introduction), str(reference), "--title", EXPLICIT_TITLE, "--toc"],
            root / "explicit-inputs.html", cwd, root / "explicit-inputs.log", report["commands"],
        )
        assert _snapshot(source) == original, "导出修改了源文件、配置或图片字节"
        image_directory = source / "本地 图片"
        isolated_images = root / f"隔离 图片-{source.name}"
        image_directory.rename(isolated_images)
        report["image_isolation"] = {
            "original_directory": str(image_directory), "isolated_directory": str(isolated_images),
            "original_directory_absent_during_browser": not image_directory.exists(),
        }
        try:
            _browser_check(root, report)
        finally:
            isolated_images.rename(image_directory)
        assert _snapshot(source) == original, "验收过程修改了源文件、配置或图片字节"
        report["artifacts_sha256"] = {
            name: hashlib.sha256((root / name).read_bytes()).hexdigest()
            for name in (
                "manual.html", "config-title.html", "explicit-inputs.html", "screen.png", "print.png", "print.pdf",
            )
        }
        report["status"] = "passed"
    except Exception as error:
        report["status"] = "failed"
        report["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        if source is not None and original is not None:
            report["source_unchanged"] = _snapshot(source) == original
        report["completed_utc"] = datetime.now(timezone.utc).isoformat()
        (root / "report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        print(f"验收产物与完整日志保留在：{root}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
