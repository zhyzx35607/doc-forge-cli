#!/usr/bin/env python3
"""用真实 CLI 和断网 Chromium 验证幻灯片、键盘操作及打印 PDF。"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
DECK_TITLE = "本地优先：离线演示"
TITLES = [
    "本地优先：把工具做成离线也能用",
    "为什么离线体验值得认真做",
    "用明确边界组织内容",
    "离线交付的检查清单",
    "一张图说明资源如何随包交付",
    "用一条命令生成，再实际验证",
    "留给团队的三个问题",
]
PRINTED_CONTENT = [
    "一场关于离线优先工程的技术分享",
    "会议现场的网络并不总是可靠",
    "用下一页放代码或图表。",
    "移动整个目录后仍可显示",
    "输出目录可以整体复制到U盘",
    "--title",
    "新同事能否用一条命令复现你的演示？",
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "slides", help="演示与验证产物目录")
    args = parser.parse_args()
    output = args.out.resolve()
    subprocess.run(
        [
            "doc-forge", "slides", "examples/slides_export/talk.md", "--out", str(output),
            "--title", DECK_TITLE,
        ],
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
            expect(page.locator(f"#slide-{number} :is(h1, h2)").first).to_have_text(TITLES[number - 1])

        current(1)
        expect(page.locator(".deck-title")).to_have_text(DECK_TITLE)
        expect(page).to_have_title(f"{TITLES[0]} · {DECK_TITLE}")
        expect(page.locator("#prev-slide")).to_be_disabled()
        page.screenshot(path=str(output / "offline-title.png"), full_page=True)
        page.keyboard.press("ArrowRight")
        current(2)
        expect(page.locator("#slide-2 li")).to_have_count(3)
        expect(page.locator("#slide-2 li").first).to_have_text("会议现场的网络并不总是可靠")
        page.keyboard.press("Space")
        current(3)
        code = page.locator("#slide-3 .codehilite")
        expect(code).to_contain_text("## 先讲问题\n\n用一页说明场景和目标。\n\n---\n\n## 再展示方案")
        assert code.locator("span").evaluate_all(
            "spans => spans.some(span => getComputedStyle(span).color !== getComputedStyle(span.parentElement).color)"
        ), "断网后代码高亮未生效"
        page.screenshot(path=str(output / "offline-code.png"), full_page=True)
        page.keyboard.press("ArrowRight")
        current(4)
        expect(page.locator("#slide-4 th")).to_have_text(["内容", "导出时的处理", "播放时的结果"])
        expect(page.locator("#slide-4 tbody tr")).to_have_count(4)
        expect(page.locator("#slide-4 td")).to_contain_text([
            "Markdown", "转为本地 HTML", "不需要在线服务",
            "代码", "保留围栏与语法样式", "字体清晰，方便讲解",
            "本地图片", "复制到输出目录并更新路径", "移动整个目录后仍可显示",
            "播放控件", "使用随包提供的脚本和样式", "键盘、目录与打印都可用",
        ])
        page.screenshot(path=str(output / "offline-table.png"), full_page=True)
        page.keyboard.press("PageDown")
        current(5)
        image = page.locator("#slide-5 img")
        expect(image).to_be_visible()
        page.wait_for_function(
            "image => image.complete && image.naturalWidth > 0", arg=image.element_handle()
        )
        assert image.evaluate("image => image.currentSrc.startsWith('file:')"), "图片未从离线目录加载"
        page.screenshot(path=str(output / "offline-image.png"), full_page=True)
        page.locator("#toc-toggle").click()
        expect(page.locator("#slide-toc")).to_be_visible()
        expect(page.locator("#slide-toc a")).to_have_count(len(TITLES))
        page.locator('#slide-toc a[href="#slide-7"]').click()
        current(7)
        expect(page.locator('#slide-toc a[href="#slide-7"]')).to_have_attribute("aria-current", "page")
        expect(page.locator("#slide-toc")).to_be_hidden()
        expect(page.locator("#next-slide")).to_be_disabled()
        page.reload()
        current(7)
        page.keyboard.press("Home")
        current(1)
        page.keyboard.press("PageDown")
        current(2)
        page.go_back()
        current(1)
        page.go_forward()
        current(2)
        page.keyboard.press("End")
        current(7)
        page.keyboard.press("PageUp")
        current(6)
        page.keyboard.press("ArrowLeft")
        current(5)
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
        expect(page.locator(".deck-header")).to_be_hidden()
        expect(page.locator(".keyboard-help")).to_be_hidden()
        expect(page.locator("#slide-toc")).to_be_hidden()
        expect(page.locator(".speaker-notes:visible")).to_have_count(0)
        expect(page.locator(".slide:visible")).to_have_count(len(TITLES))
        page.pdf(path=str(pdf_path), prefer_css_page_size=True, print_background=True)

        notes_output = output / "notes-deck"
        subprocess.run(
            ["doc-forge", "slides", "examples/slide_decks/intro.md", "--out", str(notes_output)],
            cwd=ROOT,
            check=True,
        )
        notes_page = context.new_page()
        notes_page.on("pageerror", lambda error: errors.append(str(error)))
        notes_page.goto((notes_output / "index.html").as_uri())
        expect(notes_page.locator(".slide")).to_have_count(4)
        expect(notes_page.locator(".deck-title")).to_have_text("intro")
        notes_page.keyboard.press("n")
        expect(notes_page.locator("#slide-1 .speaker-notes")).to_be_visible()
        expect(notes_page.locator("#slide-1 .speaker-notes")).to_contain_text("讲者提醒：")
        notes_page.keyboard.press("n")
        expect(notes_page.locator("#slide-1 .speaker-notes")).to_be_hidden()
        notes_page.keyboard.press("ArrowRight")
        expect(notes_page.locator("#slide-2")).to_be_visible()
        notes_page.keyboard.press("ArrowRight")
        image = notes_page.locator("#slide-3 img")
        expect(image).to_be_visible()
        notes_page.wait_for_function(
            "image => image.complete && image.naturalWidth > 0", arg=image.element_handle()
        )
        assert image.evaluate("image => image.currentSrc.startsWith('file:')"), "讲者备注示例的本地图片未加载"
        notes_page.keyboard.press("n")
        expect(notes_page.locator("#slide-3 .speaker-notes")).to_be_visible()
        expect(notes_page.locator("#slide-3 .speaker-notes")).to_contain_text("讲者提醒：")
        browser.close()

    assert not errors, f"浏览器脚本错误：{errors}"
    assert not remote_requests, f"演示尝试联网：{remote_requests}"
    pdf = PdfReader(pdf_path)
    assert len(pdf.pages) == len(TITLES), f"PDF 页数错误：{len(pdf.pages)}"
    for printed, title, content in zip(pdf.pages, TITLES, PRINTED_CONTENT, strict=True):
        text = "".join((printed.extract_text() or "").split())
        assert title in text, f"PDF 正文缺失：{title}"
        assert content in text, f"PDF 页面内容缺失：{content}"
        assert "讲者提醒：" not in text, "打印 PDF 不应包含讲者备注"
        ratio = float(printed.mediabox.width / printed.mediabox.height)
        assert abs(ratio - 16 / 9) < 0.02, f"打印页不是横向 16:9：{ratio}"
    print(
        f"冒烟验证通过：{len(TITLES)} 页，标题、列表、代码与高亮、表格、本地图片、"
        "键盘、页码、目录、地址恢复、打印布局，以及备注与中文文件名图片；"
        "远程请求 0，脚本错误 0。"
    )
    print(f"PDF：{pdf_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
