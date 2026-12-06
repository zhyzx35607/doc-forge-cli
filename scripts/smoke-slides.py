#!/usr/bin/env python3
"""用真实 CLI 和断网 Chromium 验证幻灯片、键盘操作及打印 PDF。"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
TITLES = ["把讲义带到任何地方", "用代码讲清楚", "图片也能离线", "开始你的演示"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "slides", help="演示与验证产物目录")
    args = parser.parse_args()
    output = args.out.resolve()
    subprocess.run(
        ["doc-forge", "slides", "examples/slide_decks/intro.md", "--out", str(output)],
        cwd=ROOT,
        check=True,
    )
    pdf_path = output / "slides.pdf"
    errors: list[str] = []
    remote_requests: list[str] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        context.set_offline(True)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "request",
            lambda request: remote_requests.append(request.url)
            if request.url.startswith(("http:", "https:")) else None,
        )
        page.goto((output / "index.html").as_uri())
        expect(page.locator(".slide")).to_have_count(len(TITLES))

        def current(number: int) -> None:
            expect(page.locator(f"#slide-{number}")).to_be_visible()
            expect(page.locator(".slide:visible")).to_have_count(1)
            expect(page.locator("#slide-counter")).to_have_text(f"{number} / {len(TITLES)}")
            expect(page).to_have_url(f"{(output / 'index.html').as_uri()}#slide-{number}")

        current(1)
        expect(page.locator("#prev-slide")).to_be_disabled()
        page.keyboard.press("ArrowRight")
        current(2)
        code = page.locator("#slide-2 .codehilite")
        expect(code).to_contain_text("print(")
        assert code.locator("span").evaluate_all(
            "spans => spans.some(span => getComputedStyle(span).color !== getComputedStyle(span.parentElement).color)"
        ), "断网后代码高亮未生效"
        page.keyboard.press("Space")
        current(3)
        image = page.locator("#slide-3 img")
        expect(image).to_be_visible()
        page.wait_for_function(
            "image => image.complete && image.naturalWidth > 0", arg=image.element_handle()
        )
        assert image.evaluate("image => image.currentSrc.startsWith('file:')"), "图片未从离线目录加载"
        page.screenshot(path=str(output / "offline-slides.png"), full_page=True)

        page.keyboard.press("n")
        expect(page.locator("#notes-toggle")).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#slide-3 .speaker-notes")).to_be_visible()
        expect(page.locator("#slide-3 .speaker-notes")).to_contain_text("讲者提醒：")
        page.locator("#notes-toggle").click()
        expect(page.locator("#slide-3 .speaker-notes")).to_be_hidden()
        page.locator("#toc-toggle").click()
        expect(page.locator("#slide-toc")).to_be_visible()
        page.locator('#slide-toc a[href="#slide-4"]').click()
        current(4)
        expect(page.locator("#next-slide")).to_be_disabled()
        page.reload()
        current(4)
        page.keyboard.press("Home")
        current(1)
        page.keyboard.press("PageDown")
        current(2)
        page.go_back()
        current(1)
        page.go_forward()
        current(2)
        page.keyboard.press("End")
        current(4)
        page.keyboard.press("PageUp")
        current(3)
        page.keyboard.press("ArrowLeft")
        current(2)
        page.keyboard.press("t")
        expect(page.locator("#slide-toc")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator("#slide-toc")).to_be_hidden()

        page.evaluate("window.print = () => { window.printRequested = true; }")
        page.locator("#print-slides").click()
        assert page.evaluate("window.printRequested"), "打印按钮未调用浏览器打印"
        page.locator("#notes-toggle").click()
        page.emulate_media(media="print")
        expect(page.locator(".deck-controls")).to_be_hidden()
        expect(page.locator(".speaker-notes:visible")).to_have_count(0)
        expect(page.locator(".slide:visible")).to_have_count(len(TITLES))
        page.pdf(path=str(pdf_path), prefer_css_page_size=True, print_background=True)
        browser.close()

    assert not errors, f"浏览器脚本错误：{errors}"
    assert not remote_requests, f"演示尝试联网：{remote_requests}"
    pdf = PdfReader(pdf_path)
    assert len(pdf.pages) == len(TITLES), f"PDF 页数错误：{len(pdf.pages)}"
    for printed, title in zip(pdf.pages, TITLES, strict=True):
        text = "".join((printed.extract_text() or "").split())
        assert title in text, f"PDF 正文缺失：{title}"
        assert "讲者提醒：" not in text and "上一页" not in text and "下一页" not in text
        ratio = float(printed.mediabox.width / printed.mediabox.height)
        assert abs(ratio - 16 / 9) < 0.02, f"打印页不是横向 16:9：{ratio}"
    print(f"冒烟验证通过：{len(TITLES)} 页，离线图片与高亮、键盘、目录、备注、地址恢复、打印布局。")
    print(f"PDF：{pdf_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
