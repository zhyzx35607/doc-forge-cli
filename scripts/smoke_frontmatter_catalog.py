#!/usr/bin/env python3
"""Build a Front Matter catalog with the local CLI and exercise it in Chromium."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _write_examples(source: Path) -> Path:
    source.mkdir(parents=True)
    field_guide = source / "field-guide.md"
    field_guide.write_text(
        """---
title: 山地徒步安全指南
tags:
  - 户外
  - 安全
date: 2026-12-12
category: 出行
---

# 山地徒步安全指南

出发前检查饮水、地图和急救包；沿标记路线行走。
""",
        encoding="utf-8",
    )
    cooking_guide = source / "cooking-guide.md"
    cooking_guide.write_text(
        """---
title: 家庭烘焙入门
tags: [厨房, 烘焙]
date: 2026-12-11
category: 生活
---

# 家庭烘焙入门

称量面粉和黄油，预热烤箱后再开始制作。
""",
        encoding="utf-8",
    )
    return field_guide


def _run_cli(source: Path, output: Path) -> None:
    command = [
        sys.executable,
        "-m",
        "doc_forge.cli",
        "catalog",
        str(source),
        "--out",
        str(output),
    ]
    result = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    if result.returncode:
        raise RuntimeError(f"catalog CLI failed with exit code {result.returncode}")
    if not output.is_file():
        raise FileNotFoundError(f"catalog CLI did not create its output: {output}")


def _check_browser(catalog: Path, field_guide: Path) -> None:
    try:
        from playwright.sync_api import expect, sync_playwright
    except ImportError as error:
        raise RuntimeError(
            "Playwright is required; install the project's test extra before running this smoke."
        ) from error

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=True)
        except Exception as error:
            raise RuntimeError(
                "Chromium is unavailable. This smoke does not install browsers; "
                "reuse an installed browser with PLAYWRIGHT_BROWSERS_PATH."
            ) from error
        try:
            context = browser.new_context()
            page = context.new_page()
            page.set_default_timeout(10_000)
            page.goto(catalog.as_uri())

            search = page.locator("#search")
            tag_filter = page.locator("#tag-filter")
            results = page.locator("#results")
            expect(search).to_be_visible()
            expect(tag_filter).to_be_visible()
            expect(page.locator("#results a[data-doc-link]")).to_have_count(2)
            expect(results).to_be_visible()

            search.fill("徒步安全")
            expect(page.locator("#results a[data-doc-link]:visible")).to_have_count(1)
            expect(results).to_contain_text("山地徒步安全指南")
            expect(results).not_to_contain_text("家庭烘焙入门")
            print("PASS 关键词搜索")

            search.fill("")
            tag_filter.select_option(label="安全")
            expect(page.locator("#results a[data-doc-link]:visible")).to_have_count(1)
            expect(results).to_contain_text("山地徒步安全指南")
            expect(results).not_to_contain_text("家庭烘焙入门")
            print("PASS 标签筛选")

            document_link = page.locator('#results a[data-doc-link]:visible').filter(
                has_text="山地徒步安全指南"
            )
            expect(document_link).to_be_visible()
            target = document_link.get_attribute("target")
            if target == "_blank":
                with page.expect_popup() as popup_info:
                    document_link.click()
                document_page = popup_info.value
            else:
                document_link.click()
                document_page = page

            expect(document_page).to_have_url(field_guide.as_uri())
            expect(document_page.locator("body")).to_contain_text(
                "出发前检查饮水、地图和急救包"
            )
            print("PASS 文档链接打开原 Markdown 与预期内容")
            context.close()
        finally:
            browser.close()


def main() -> int:
    with tempfile.TemporaryDirectory(
        prefix="doc-forge-frontmatter-catalog-", dir=tempfile.gettempdir()
    ) as temporary:
        work = Path(temporary)
        source = work / "documents"
        catalog = work / "catalog.html"
        field_guide = _write_examples(source)
        _run_cli(source, catalog)
        _check_browser(catalog, field_guide)
    print("Front Matter catalog smoke passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
