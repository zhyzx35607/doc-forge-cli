#!/usr/bin/env python3
"""用示例名单运行合并命令，并在断网状态打开索引和文档。"""

from __future__ import annotations

import argparse
import csv
from html.parser import HTMLParser
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "template_merge"
TEMPLATE = EXAMPLE / "invitation.md"
ROSTER = EXAMPLE / "attendees.csv"


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"br", "h1", "h2", "h3", "li", "p"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _markdown_text(markdown: str) -> str:
    parser = _TextExtractor()
    parser.feed(MarkdownIt().render(markdown))
    return " ".join("".join(parser.parts).split())


def _command(*arguments: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", *(str(arg) for arg in arguments)],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _check_errors(directory: Path, rows: list[dict[str, str]]) -> None:
    missing = directory / "缺列.csv"
    _write_csv(missing, [{key: value for key, value in rows[0].items() if key != "备注"}])
    output = directory / "缺列输出"
    result = _command("merge", TEMPLATE, missing, "--out", output, "--name-field", "姓名")
    message = result.stdout + result.stderr
    assert result.returncode and "备注" in message
    assert "模板第 17 行" in message, "缺失字段提示应包含模板行号"
    assert not output.exists(), "缺列校验失败后不应创建输出"

    duplicate = directory / "重名.csv"
    _write_csv(duplicate, [rows[0], rows[0]])
    output = directory / "重名输出"
    result = _command("merge", TEMPLATE, duplicate, "--out", output, "--name-field", "姓名")
    message = result.stdout + result.stderr
    assert result.returncode and "重复" in message and "第 2、3 行" in message
    assert not output.exists(), "重名校验失败后不应创建输出"


def _check_input_protection(directory: Path) -> None:
    row = {"姓名": "林溪", "日期": "2027年5月20日"}
    template_text = "# {{姓名}}\n\n{{日期}}\n"
    for input_name, suffix in (("模板", ".md"), ("CSV", ".html")):
        folder = directory / input_name
        folder.mkdir()
        template = folder / (f"doc-林溪{suffix}" if input_name == "模板" else "模板.md")
        template.write_text(template_text, encoding="utf-8")
        roster = folder / ("名单.csv" if input_name == "模板" else f"doc-林溪{suffix}")
        _write_csv(roster, [row])
        collision = template if input_name == "模板" else roster
        original = collision.read_bytes()
        result = _command("merge", template, roster, "--out", folder, "--name-field", "姓名")
        assert result.returncode, f"生成操作不应覆盖{input_name}输入"
        assert collision.read_bytes() == original, f"{input_name}输入被覆盖"
        assert not (folder / "index.html").exists()


def _check_offline_browser(index: Path, html_files: list[Path], rows: list[dict[str, str]]) -> None:
    from playwright.sync_api import sync_playwright

    requests: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            context = browser.new_context()
            context.set_offline(True)
            page = context.new_page()
            page.on("request", lambda request: requests.append(request.url)
                    if request.url.startswith(("http:", "https:")) else None)
            page.goto(index.as_uri())
            assert "批量生成文档索引" in page.locator("body").inner_text()
            links = page.locator("ol a")
            assert links.count() == 20, "索引应包含 10 份 HTML 和 10 份 Markdown 链接"
            for link in links.all():
                href = link.get_attribute("href")
                assert href and (index.parent / unquote(href)).is_file(), f"无效索引链接：{href}"

            page.locator('ol a[href$=".html"]').first.click()
            assert page.locator("body").inner_text(), "索引链接没有打开 HTML 文档"
            for path in html_files:
                page.goto(path.as_uri())
                body = " ".join(page.locator("body").inner_text().split())
                row = next((item for item in rows if item["姓名"] in body), None)
                assert row and row["日期"] in body and row["备注"].replace("\n", " ") in body
                assert page.locator("script").count() == 0, f"{path.name} 出现可执行脚本"
                if "<东门>" in row["备注"]:
                    assert "{{姓名}}" in body and "<东门>" in body and "& 标记" in body, (
                        "特殊字符或占位符样式的 CSV 内容未按普通文本显示"
                    )
        finally:
            browser.close()
    assert not requests, f"断网浏览产生了外部请求：{requests}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="保留生成文件的目录")
    args = parser.parse_args()

    with ROSTER.open("r", encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    assert len(rows) == 10, f"示例名单应有 10 行，实际为 {len(rows)} 行"
    template_before, roster_before = TEMPLATE.read_bytes(), ROSTER.read_bytes()

    help_result = _command("merge", "--help")
    assert help_result.returncode == 0 and "用法：" in help_result.stdout
    assert "--preview" in help_result.stdout

    preview = _command("merge", TEMPLATE, ROSTER, "--name-field", "姓名", "--preview", "2")
    assert preview.returncode == 0, preview.stderr
    assert rows[0]["姓名"] in preview.stdout and rows[0]["日期"] in preview.stdout
    assert rows[0]["备注"] in preview.stdout

    if args.out:
        output = args.out.resolve()
        output.mkdir(parents=True, exist_ok=True)
        assert not any(output.iterdir()), "--out 目录必须为空"
        temp = None
    else:
        temp = tempfile.TemporaryDirectory(prefix="merge-smoke-", dir=ROOT)
        output = Path(temp.name) / "生成结果"

    try:
        result = _command("merge", TEMPLATE, ROSTER, "--out", output, "--name-field", "姓名")
        assert result.returncode == 0, result.stderr or result.stdout
        index = output / "index.html"
        markdown_files = sorted(output.glob("*.md"))
        html_files = sorted(path for path in output.glob("*.html") if path != index)
        assert index.is_file() and len(markdown_files) == len(html_files) == 10
        for row in rows:
            document = next(path for path in markdown_files if row["姓名"] in path.read_text(encoding="utf-8"))
            text = document.read_text(encoding="utf-8")
            rendered_text = _markdown_text(text)
            formatted_note = " ".join(row["备注"].split())
            assert row["姓名"] in rendered_text and row["日期"] in rendered_text
            assert formatted_note in rendered_text

        _check_errors(output.parent, rows)
        _check_input_protection(output.parent)
        _check_offline_browser(index, html_files, rows)
        assert TEMPLATE.read_bytes() == template_before and ROSTER.read_bytes() == roster_before
        print(f"冒烟验证通过：中文帮助、单行预览、10 份文档、缺列/重名提示、输入保护和断网浏览。\n生成目录：{output}")
    finally:
        if temp:
            temp.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
