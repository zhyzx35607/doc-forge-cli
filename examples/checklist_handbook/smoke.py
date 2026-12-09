"""真实生成离线清单手册，并用 Chromium 验收本地进度交互。"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = Path(__file__).resolve().parent
SOURCE = EXAMPLE / "设备安装.md"
COMPLETED_COUNT = 3


def source_task_labels() -> list[str]:
    return re.findall(
        r"^\s*-\s+\[[ xX]\]\s+(.+?)\s*$",
        SOURCE.read_text(encoding="utf-8"),
        re.MULTILINE,
    )


class ResourceParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.resources: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag in {"script", "img", "source", "audio", "video", "iframe"}:
            if values.get("src"):
                self.resources.append(values["src"] or "")
        elif tag == "link" and values.get("href"):
            rel = (values.get("rel") or "").lower().split()
            if any(value in rel for value in ("stylesheet", "icon", "preload", "modulepreload")):
                self.resources.append(values["href"] or "")


def verify_local_resources(site: Path) -> None:
    for page in site.rglob("*.html"):
        parser = ResourceParser()
        parser.feed(page.read_text(encoding="utf-8"))
        for resource in parser.resources:
            parts = urlsplit(resource)
            if parts.scheme or parts.netloc:
                raise RuntimeError(f"离线页面引用了外部资源：{page.name} -> {resource}")
            if not parts.path:
                continue
            target = (page.parent / unquote(parts.path)).resolve()
            if site.resolve() not in target.parents and target != site.resolve():
                raise RuntimeError(f"页面资源指向输出目录之外：{resource}")
            if not target.is_file():
                raise RuntimeError(f"页面引用的本地资源不存在：{target}")


def build_handbook(cli: str, destination: Path) -> None:
    subprocess.run(
        [cli, "checklist-handbook", str(SOURCE), "--out", str(destination)],
        cwd=ROOT,
        check=True,
    )
    index = destination / "index.html"
    if not index.is_file():
        raise RuntimeError(f"CLI 未生成手册首页：{index}")
    verify_local_resources(destination)
    page = index.read_text(encoding="utf-8")
    if SOURCE.stem not in page:
        raise RuntimeError("生成的手册中缺少设备安装标题")
    for task in source_task_labels():
        if task not in page:
            raise RuntimeError(f"生成的手册中缺少源 Markdown 任务：{task}")


def checked_items(page) -> list[bool]:
    boxes = page.locator("#checklist-handbook input[type=checkbox]")
    return [bool(boxes.nth(index).is_checked()) for index in range(boxes.count())]


def assert_summary(page, done: int, total: int) -> None:
    summary = page.locator("#progress-summary").inner_text()
    numbers = [int(number) for number in re.findall(r"\d+", summary)]
    if numbers[:2] != [done, total]:
        raise RuntimeError(f"进度显示不正确，应为 {done}/{total}，实际为：{summary!r}")


def assert_section_progress(page) -> None:
    expected: dict[str, list[int]] = {}
    boxes = page.locator("#checklist-handbook input.task-checkbox")
    for box in boxes.all():
        for section_id in json.loads(box.get_attribute("data-section-ids") or "[]"):
            counts = expected.setdefault(section_id, [0, 0])
            counts[1] += 1
            if box.is_checked():
                counts[0] += 1

    badges = page.locator("[data-section-progress]")
    for badge in badges.all():
        section_id = badge.get_attribute("data-section-progress") or ""
        counts = expected.get(section_id)
        if counts is None:
            raise RuntimeError(f"手册显示了没有对应任务的章节进度：{section_id}")
        numbers = [int(number) for number in re.findall(r"\d+", badge.inner_text())]
        percent = round(counts[0] / counts[1] * 100)
        if numbers[:3] != [counts[0], counts[1], percent]:
            raise RuntimeError(
                f"章节进度不正确，{section_id} 应为 {counts[0]}/{counts[1]}，实际为：{badge.inner_text()!r}"
            )
    if badges.count() != len(expected):
        raise RuntimeError(f"章节进度标记数量不正确，应为 {len(expected)}，实际为 {badges.count()}")


def import_progress(page, progress_file: Path) -> None:
    control = page.locator("#import-progress")
    tag = control.evaluate("element => element.tagName.toLowerCase()")
    if tag == "input" and control.get_attribute("type") == "file":
        control.set_input_files(progress_file)
    else:
        with page.expect_file_chooser() as chooser:
            control.click()
        chooser.value.set_files(progress_file)


def exercise_browser(site: Path, progress_file: Path) -> int:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise RuntimeError(
            "浏览器验收需要 Playwright。请安装项目测试依赖并运行 `playwright install chromium`。"
        ) from error

    with sync_playwright() as playwright:
        profile = progress_file.parent / "browser-profile"
        browser = None
        first_context = playwright.chromium.launch_persistent_context(
            profile,
            headless=True,
            args=["--allow-file-access-from-files"],
            accept_downloads=True,
        )
        try:
            first_context.set_offline(True)
            page = first_context.pages[0]
            requests: list[str] = []
            errors: list[str] = []
            page.on("request", lambda request: requests.append(request.url))
            page.on("pageerror", lambda error: errors.append(str(error)))
            index = site / "index.html"
            page.goto(index.as_uri(), wait_until="load")

            boxes = page.locator("#checklist-handbook input[type=checkbox]")
            total = boxes.count()
            expected_labels = source_task_labels()
            if total != len(expected_labels):
                raise RuntimeError(f"源 Markdown 有 {len(expected_labels)} 项，生成页面有 {total} 项")
            if total < COMPLETED_COUNT:
                raise RuntimeError(f"预期至少 {COMPLETED_COUNT} 个清单项，实际找到 {total} 个")
            for index_in_list, box in enumerate(boxes.all()):
                if not (box.get_attribute("aria-label") or "").strip():
                    raise RuntimeError("清单项缺少可读的任务标签")
                task = expected_labels[index_in_list]
                if boxes.nth(index_in_list).get_attribute("aria-label") != task:
                    raise RuntimeError(f"生成页面中的任务标签与源 Markdown 不一致：{task}")
            code = "\n".join(page.locator("#checklist-handbook pre code").all_text_contents())
            for command in ("ip address", "ip route", "ipconfig /all"):
                if command not in code:
                    raise RuntimeError(f"手册没有保留示例代码块中的命令：{command}")
            if not page.locator("#checklist-handbook img").evaluate_all(
                "images => images.length > 0 && images.every(image => image.complete && image.naturalWidth > 0)"
            ):
                raise RuntimeError("手册未离线加载本地示意图")
            if any(checked_items(page)):
                raise RuntimeError("新生成的手册不应预先勾选清单项")
            assert_summary(page, 0, total)
            assert_section_progress(page)

            for index_in_list in range(COMPLETED_COUNT):
                boxes.nth(index_in_list).check()
            expected = [True] * COMPLETED_COUNT + [False] * (total - COMPLETED_COUNT)
            if checked_items(page) != expected:
                raise RuntimeError("浏览器未能勾选预期的前三项")
            assert_summary(page, COMPLETED_COUNT, total)
            assert_section_progress(page)

            page.locator("#show-incomplete").click()
            visible_boxes = page.locator("#checklist-handbook input[type=checkbox]:visible").count()
            if visible_boxes != total - COMPLETED_COUNT:
                raise RuntimeError(
                    f"只看未完成未正确筛选：预期 {total - COMPLETED_COUNT} 项，实际 {visible_boxes} 项"
                )
            page.locator("#show-incomplete").click()

            page.reload(wait_until="load")
            if checked_items(page) != expected:
                raise RuntimeError("刷新后本机进度没有恢复")
            assert_summary(page, COMPLETED_COUNT, total)
            assert_section_progress(page)

            first_context.close()
            first_context = playwright.chromium.launch_persistent_context(
                profile,
                headless=True,
                args=["--allow-file-access-from-files"],
                accept_downloads=True,
            )
            first_context.set_offline(True)
            page = first_context.pages[0]
            page.on("request", lambda request: requests.append(request.url))
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(index.as_uri(), wait_until="load")
            if checked_items(page) != expected:
                raise RuntimeError("完整关闭浏览器并使用原资料目录重启后，本机进度没有恢复")
            assert_summary(page, COMPLETED_COUNT, total)
            assert_section_progress(page)

            with page.expect_download() as download:
                page.locator("#export-progress").click()
            download.value.save_as(progress_file)
            if not progress_file.is_file() or progress_file.stat().st_size == 0:
                raise RuntimeError("导出的进度文件为空或未生成")

            first_context.close()
            browser = playwright.chromium.launch(
                headless=True, args=["--allow-file-access-from-files"]
            )
            second_context = browser.new_context()
            second_context.set_offline(True)
            imported_page = second_context.new_page()
            imported_page.on("request", lambda request: requests.append(request.url))
            imported_page.on("pageerror", lambda error: errors.append(str(error)))
            imported_page.goto(index.as_uri(), wait_until="load")
            if any(checked_items(imported_page)):
                raise RuntimeError("新浏览器上下文不应自动读取另一上下文的本机进度")
            import_progress(imported_page, progress_file)
            imported_page.wait_for_function(
                "() => [...document.querySelectorAll('#checklist-handbook input[type=checkbox]')].slice(0, 3).every(box => box.checked)",
                timeout=5000,
            )
            if checked_items(imported_page) != expected:
                raise RuntimeError("导入进度后未恢复原来的勾选项")
            assert_summary(imported_page, COMPLETED_COUNT, total)
            assert_section_progress(imported_page)

            imported_page.reload(wait_until="load")
            if checked_items(imported_page) != expected:
                raise RuntimeError("导入的进度在刷新后没有保留")
            assert_section_progress(imported_page)
            imported_page.locator("#show-incomplete").click()
            imported_page.emulate_media(media="print")
            if not imported_page.evaluate("() => matchMedia('print').matches"):
                raise RuntimeError("浏览器未进入打印媒体视图")
            if checked_items(imported_page) != expected:
                raise RuntimeError("打印视图未保留当前勾选状态")
            if imported_page.locator("#checklist-handbook input[type=checkbox]:visible").count() != total:
                raise RuntimeError("打印视图未显示全部清单项")
            print_marks = imported_page.locator(
                "#checklist-handbook input[type=checkbox]"
            ).evaluate_all(
                "boxes => boxes.map(box => getComputedStyle(box, '::after').content)"
            )
            expected_marks = ['"✓"'] * COMPLETED_COUNT + ["none"] * (total - COMPLETED_COUNT)
            if print_marks != expected_marks:
                raise RuntimeError("打印样式没有按当前勾选状态显示勾选符号")
            if not imported_page.pdf():
                raise RuntimeError("浏览器未能生成打印预览 PDF")
            imported_page.emulate_media(media="screen")
            imported_page.evaluate(
                """() => {
                  const print = window.print.bind(window);
                  window.__checklistPrintCalled = false;
                  window.print = () => {
                    window.__checklistPrintCalled = true;
                    print();
                  };
                }"""
            )
            imported_page.locator("#print-handbook").click()
            if not imported_page.evaluate("() => window.__checklistPrintCalled"):
                raise RuntimeError("打印按钮没有调用浏览器打印功能")

            imported_page.emulate_media(media="screen")
            imported_page.on("dialog", lambda dialog: dialog.accept())
            imported_page.locator("#clear-progress").click()
            imported_page.wait_for_function(
                "() => [...document.querySelectorAll('#checklist-handbook input[type=checkbox]')].every(box => !box.checked)",
                timeout=5000,
            )
            assert_summary(imported_page, 0, total)
            assert_section_progress(imported_page)
            imported_page.reload(wait_until="load")
            if any(checked_items(imported_page)):
                raise RuntimeError("清空后的进度在刷新后没有保留")
            assert_summary(imported_page, 0, total)
            assert_section_progress(imported_page)

            unexpected = [url for url in requests if not url.startswith(("file:", "data:"))]
            if unexpected:
                raise RuntimeError(f"离线页面尝试请求非本地资源：{unexpected}")
            if errors:
                raise RuntimeError(f"手册交互出现浏览器错误：{errors}")
            second_context.close()
        finally:
            first_context.close()
            if browser is not None:
                browser.close()
        return total


def main() -> int:
    cli = shutil.which("doc-forge")
    if cli is None:
        raise RuntimeError(
            "未找到已安装的 doc-forge 命令，请先运行 `python -m pip install -e .`。"
        )
    if not SOURCE.is_file():
        raise RuntimeError(f"缺少示例 Markdown：{SOURCE}")
    help_text = subprocess.run(
        [cli, "--help"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout
    if "checklist-handbook" not in help_text:
        raise RuntimeError("当前安装的 doc-forge 未注册 checklist-handbook 子命令，请重新安装当前仓库。")

    original = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="doc-forge-checklist-smoke-", dir=ROOT) as temp_dir:
        base = Path(temp_dir)
        site = base / "handbook"
        build_handbook(cli, site)
        total = exercise_browser(site, base / "progress.json")
    if hashlib.sha256(SOURCE.read_bytes()).hexdigest() != original:
        raise RuntimeError("生成手册或浏览器验收改写了源 Markdown")

    print(
        f"清单手册冒烟检查通过：真实 CLI 构建，{total} 项任务；"
        "断网本地图片与代码块、刷新与浏览器重启后的进度恢复、未完成筛选、"
        "进度导入导出、清空和打印勾选状态；远程请求 0，页面错误 0，源 Markdown SHA-256 未改变。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
