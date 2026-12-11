#!/usr/bin/env python3
"""用真实 CLI、断网浏览器和打印 PDF 冒烟验证幻灯片示例。"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples" / "slides_export" / "talk.md"
TITLES = [
    "本地优先：把工具做成离线也能用",
    "为什么离线体验值得认真做",
    "用明确边界组织内容",
    "离线交付的检查清单",
    "一张图说明资源如何随包交付",
    "用一条命令生成，再实际验证",
    "留给团队的三个问题",
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        "--output",
        type=Path,
        dest="out",
        default=ROOT / "dist" / "slides-smoke",
        help="演示与 PDF 输出目录",
    )
    output = parser.parse_args().out.resolve()
    output.mkdir(parents=True, exist_ok=True)

    executable = shutil.which("doc-forge")
    if not executable:
        parser.error("找不到已安装的 doc-forge 命令；请先运行 uv sync --extra test")
    help_result = subprocess.run(
        [executable, "slides", "--help"],
        cwd=output.parent,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "讲者备注" in help_result.stdout, "CLI 帮助没有说明讲者备注"
    subprocess.run(
        [
            executable,
            "slides",
            str(SOURCE),
            "--out",
            str(output),
            "--title",
            "离线演示冒烟检查",
        ],
        cwd=output.parent,
        check=True,
    )

    index = output / "index.html"
    pdf_path = output / "slides.pdf"
    pdf_path.unlink(missing_ok=True)
    resources = (
        output / "_docforge" / "slides.css",
        output / "_docforge" / "slides.js",
        output / "_docforge" / "code.css",
    )
    for path in resources:
        assert path.is_file(), f"离线演示缺少本地资源：{path.relative_to(output)}"
    images = tuple((output / "assets").glob("*"))
    assert images, "离线演示没有打包示例图片"
    document = index.read_text(encoding="utf-8")
    assert '<h1 class="deck-title">离线演示冒烟检查</h1>' in document, (
        "CLI --title 未应用到演示标题"
    )
    assert not re.search(r"(?:href|src)=\"https?://", document), (
        "生成的 HTML 引用了网络资源"
    )
    errors: list[str] = []
    remote_requests: list[str] = []
    page_url = index.as_uri()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        context.set_offline(True)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "request",
            lambda request: (
                remote_requests.append(request.url)
                if request.url.startswith(("http:", "https:"))
                else None
            ),
        )
        page.goto(page_url)
        expect(page.locator(".slide")).to_have_count(len(TITLES))

        def current(number: int) -> None:
            expect(page.locator(".slide:visible")).to_have_count(1)
            expect(page.locator(f"#slide-{number}")).to_be_visible()
            expect(page.locator("#slide-counter")).to_have_text(
                f"{number} / {len(TITLES)}"
            )
            expect(page).to_have_url(f"{page_url}#slide-{number}")
            expect(page.locator(f"#slide-{number} :is(h1, h2)").first).to_have_text(
                TITLES[number - 1]
            )

        current(1)
        page.goto(f"{page_url}#slide-4")
        current(4)
        page.reload()
        current(4)
        expect(page.locator("#slide-4 .speaker-notes")).to_be_hidden()
        jump = page.locator("#slide-jump")
        jump.fill("2")
        jump.press("Enter")
        current(2)
        page.go_back()
        current(4)
        page.go_forward()
        current(2)
        page.goto(page_url)
        current(1)

        expect(page.locator("#slide-1 .speaker-notes")).to_be_hidden()
        page.keyboard.press("ArrowRight")
        current(2)
        page.keyboard.press("ArrowLeft")
        current(1)
        page.keyboard.press("PageDown")
        current(2)
        page.keyboard.press("PageUp")
        current(1)
        page.keyboard.press("End")
        current(len(TITLES))
        expect(page.locator("#next-slide")).to_be_disabled()
        page.keyboard.press("Home")
        current(1)
        expect(page.locator("#prev-slide")).to_be_disabled()
        page.keyboard.press("t")
        expect(page.locator("#slide-toc")).to_be_visible()
        page.locator('#slide-toc a[href="#slide-2"]').click()
        current(2)
        expect(page.locator("#slide-toc")).to_be_hidden()
        page.locator("#prev-slide").click()
        current(1)
        page.locator("#next-slide").click()
        current(2)
        page.keyboard.press("Space")
        current(3)
        expect(page.locator("#slide-3 pre.codehilite")).to_contain_text(
            "## 先讲问题"
        )
        page.reload()
        current(3)
        expect(page.locator("#slide-3 .speaker-notes")).to_be_hidden()
        jump = page.locator("#slide-jump")
        jump.fill("5")
        jump.press("Enter")
        current(5)
        jump.fill("5.5")
        jump.press("Tab")
        current(5)
        expect(page.locator("#slide-5 .speaker-notes")).to_be_hidden()

        theme = page.locator("#theme-toggle")
        expect(theme).to_have_attribute("aria-pressed", "false")
        expect(page.locator("body")).to_have_attribute("data-theme", "light")
        theme.click()
        expect(theme).to_have_attribute("aria-pressed", "true")
        expect(page.locator("body")).to_have_attribute("data-theme", "dark")
        theme.click()
        expect(theme).to_have_attribute("aria-pressed", "false")
        expect(page.locator("body")).to_have_attribute("data-theme", "light")

        image = page.locator("#slide-5 img")
        expect(image).to_be_visible()
        assert image.get_attribute("src", timeout=5000).startswith("assets/")
        page.wait_for_function(
            "image => image.complete && image.naturalWidth > 0",
            arg=image.element_handle(),
        )
        assert image.evaluate("image => image.currentSrc.startsWith('file:')"), (
            "图片没有从本地加载"
        )
        image.click()
        lightbox = page.locator("#image-lightbox")
        expect(lightbox).to_be_visible()
        expect(lightbox.locator("img")).to_have_attribute(
            "alt", "讲稿、导出器和离线演示之间的关系"
        )
        page.keyboard.press("ArrowRight")
        current(5)
        page.keyboard.press("ArrowLeft")
        current(5)
        page.locator("#close-image-lightbox").click()
        expect(lightbox).to_be_hidden()
        image.focus()
        image.press("Enter")
        expect(lightbox).to_be_visible()
        page.keyboard.press("Escape")
        expect(lightbox).to_be_hidden()
        expect(image).to_be_focused()

        page.keyboard.press("n")
        notes = page.locator("#slide-5 .speaker-notes")
        expect(notes).to_be_visible()
        expect(notes).to_contain_text("可点击图片放大")
        page.keyboard.press("Escape")
        expect(notes).to_be_hidden()
        page.keyboard.press("n")
        expect(notes).to_be_visible()
        page.locator("#notes-toggle").click()
        expect(notes).to_be_hidden()
        page.locator("#notes-toggle").click()
        expect(notes).to_be_visible()

        jump.fill("7")
        jump.press("Enter")
        current(7)
        final_notes = page.locator("#slide-7 .speaker-notes")
        expect(final_notes).to_be_visible()
        expect(final_notes).to_contain_text("邀请听众各选一个问题")
        page.reload()
        current(7)
        expect(final_notes).to_be_hidden()
        expect(page.locator("#notes-toggle")).to_have_attribute("aria-pressed", "false")
        page.keyboard.press("n")
        expect(final_notes).to_be_visible()

        page.emulate_media(media="print")
        expect(page.locator(".slide:visible")).to_have_count(len(TITLES))
        expect(page.locator(".speaker-notes:visible")).to_have_count(0)
        expect(page.locator(".deck-controls")).to_be_hidden()
        overflows = page.evaluate(
            """() => [...document.querySelectorAll('.slide')].map((slide) => {
              const content = slide.querySelector('.slide-content');
              const last = content.lastElementChild;
              const style = getComputedStyle(content);
              const bottom = content.getBoundingClientRect().bottom
                - parseFloat(style.paddingBottom);
              return {
                page: slide.id,
                lastElement: last?.tagName,
                overflow: last
                  ? Math.ceil(last.getBoundingClientRect().bottom - bottom)
                  : 0,
              };
            })"""
        )
        assert all(item["overflow"] <= 1 for item in overflows), (
            f"打印正文超出幻灯片下边界：{overflows}"
        )
        assert image.evaluate(
            "image => getComputedStyle(image).display !== 'none' && image.getBoundingClientRect().width > 0"
        ), "打印样式没有保留本地图片"
        page.pdf(path=str(pdf_path), prefer_css_page_size=True, print_background=True)
        browser.close()

    assert not errors, f"浏览器脚本错误：{errors}"
    assert not remote_requests, f"离线演示发出了网络请求：{remote_requests}"
    pdf = PdfReader(pdf_path)
    assert len(pdf.pages) == len(TITLES), f"PDF 页数错误：{len(pdf.pages)}"

    def compact(text: str) -> str:
        return "".join(unicodedata.normalize("NFKC", text).split())

    for printed, title in zip(pdf.pages, TITLES, strict=True):
        text = compact(printed.extract_text() or "")
        assert compact(title) in text, f"PDF 缺少页面标题：{title}"
        assert "讲者提示：" not in text, "打印 PDF 不应包含讲者备注"
        ratio = float(printed.mediabox.width / printed.mediabox.height)
        assert abs(ratio - 16 / 9) < 0.02, f"PDF 不是横向 16:9：{ratio}"
    code_text = compact(pdf.pages[2].extract_text() or "")
    assert "##先讲问题" in code_text, "PDF 缺少 Markdown 代码示例"
    image_text = compact(pdf.pages[4].extract_text() or "")
    assert "doc-forge" in image_text and "离线演示" in image_text, (
        "PDF 缺少已打包的本地图示"
    )
    last_page_text = compact(pdf.pages[-1].extract_text() or "")
    assert "新同事" in last_page_text, "PDF 缺少最后一页的正文"
    pdf_text = "".join((printed.extract_text() or "") for printed in pdf.pages)
    printed_text = compact(pdf_text)
    notes = re.findall(
        r"<!--\s*notes:(.*?)-->",
        SOURCE.read_text(encoding="utf-8"),
        re.DOTALL | re.IGNORECASE,
    )
    for note in notes:
        note_text = re.sub(r"<[^>]+>", "", note)
        assert compact(note_text) not in printed_text, "打印 PDF 包含讲者备注"

    print(
        f"冒烟验证通过：断网播放、键盘翻页、页码定位、备注切换与 {len(pdf.pages)} 页 PDF。"
    )
    print(f"PDF：{pdf_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
