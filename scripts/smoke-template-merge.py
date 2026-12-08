#!/usr/bin/env python3
"""用示例名单运行合并命令，并断网打开索引和生成文档。"""

from __future__ import annotations

import argparse
import csv
import html
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "template_merge"
TEMPLATE = EXAMPLE / "invitation.md"
ROSTER = EXAMPLE / "attendees.csv"
PLACEHOLDER = re.compile(r"\{\{([^{}]+)\}\}")


def _command(*arguments: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", *(str(argument) for argument in arguments)],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def _read_roster() -> tuple[list[dict[str, str]], list[int]]:
    rows: list[dict[str, str]] = []
    line_numbers: list[int] = []
    with ROSTER.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source, strict=True)
        headers = next(reader)
        previous_line = reader.line_num
        for values in reader:
            start_line = previous_line + 1
            previous_line = reader.line_num
            if values:
                rows.append(dict(zip(headers, values, strict=True)))
                line_numbers.append(start_line)
    return rows, line_numbers


def _run_invalid(
    template: Path, roster: Path, output: Path, expected_text: str
) -> str:
    existed_before = output.exists()
    files_before = (
        {
            path.relative_to(output): path.read_bytes()
            for path in output.rglob("*")
            if path.is_file()
        }
        if output.is_dir()
        else None
    )
    directories_before = (
        {path.relative_to(output) for path in output.rglob("*") if path.is_dir()}
        if output.is_dir()
        else None
    )
    result = _command(
        "merge", template, roster, "--out", output, "--name-field", "姓名"
    )
    message = result.stdout + result.stderr
    assert result.returncode != 0, f"错误输入意外成功：{message}"
    assert expected_text in message, f"错误提示缺少 {expected_text!r}：{message}"
    if not existed_before:
        assert not output.exists(), f"校验失败前创建了输出目录：{output}"
    else:
        assert output.is_dir(), f"校验过程移除了原有目录：{output}"
        assert {
            path.relative_to(output): path.read_bytes()
            for path in output.rglob("*")
            if path.is_file()
        } == files_before, f"校验失败时改动了目录中的文件：{output}"
        assert {
            path.relative_to(output) for path in output.rglob("*") if path.is_dir()
        } == directories_before, f"校验失败时改动了目录结构：{output}"
    return message


def _validate_invalid_inputs(directory: Path, fields: list[str]) -> None:
    rows, _ = _read_roster()
    missing_field = next(field for field in fields if field not in {"姓名", "日期"})
    reduced_headers = [field for field in rows[0] if field != missing_field]
    missing_csv = directory / "缺少字段.csv"
    with missing_csv.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=reduced_headers)
        writer.writeheader()
        writer.writerow({key: rows[0][key] for key in reduced_headers})
    _run_invalid(TEMPLATE, missing_csv, directory / "缺失字段输出", missing_field)

    duplicate_csv = directory / "重名.csv"
    duplicate_rows = [dict(rows[0]), dict(rows[0])]
    with duplicate_csv.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(duplicate_rows)
    message = _run_invalid(
        TEMPLATE, duplicate_csv, directory / "重名输出", "重复"
    )
    assert "第 2、3 行" in message, (
        f"重名提示没有定位两条 CSV 记录：{message}"
    )


def _validate_input_overwrite(directory: Path) -> None:
    row = {"姓名": "林溪", "日期": "2027年5月20日"}
    template_text = "# {{姓名}}\n\n{{日期}}\n"

    template_collision = directory / "模板冲突"
    template_collision.mkdir()
    template = template_collision / "doc-林溪.md"
    template.write_text(template_text, encoding="utf-8")
    roster = template_collision / "名单.csv"
    with roster.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
    original_template = template.read_bytes()
    _run_invalid(template, roster, template_collision, "覆盖")
    assert template.read_bytes() == original_template, "模板文件被覆盖"

    csv_collision = directory / "CSV冲突"
    csv_collision.mkdir()
    template = csv_collision / "模板.md"
    template.write_text(template_text, encoding="utf-8")
    roster = csv_collision / "doc-林溪.html"
    with roster.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
    original_csv = roster.read_bytes()
    _run_invalid(template, roster, csv_collision, "覆盖")
    assert roster.read_bytes() == original_csv, "CSV 文件被覆盖"


def _browser_check(index_path: Path, html_paths: list[Path], rows: list[dict[str, str]], fields: set[str]) -> bool:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("浏览器验证跳过：未安装 Playwright；静态 HTML 检查已完成。")
        return False

    requests: list[str] = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = browser.new_context()
                context.set_offline(True)
                page = context.new_page()
                page.on(
                    "request",
                    lambda request: requests.append(request.url)
                    if request.url.startswith(("http:", "https:")) else None,
                )
                page.goto(index_path.as_uri())
                assert "批量生成文档索引" in page.locator("body").inner_text()
                links = page.locator("ol a")
                assert links.count() == 20, "索引应包含每行 HTML 和 Markdown 链接"
                for link in links.all():
                    href = link.get_attribute("href")
                    assert href, "索引链接缺少目标地址"
                    target = (index_path.parent / unquote(href)).resolve()
                    assert target.is_file(), f"索引链接目标不存在：{href}"

                # Follow a real relative link from the index while the browser is offline.
                first_html_link = page.locator('ol a[href$=".html"]').first
                first_html_link.click()
                linked_body = " ".join(page.locator("body").inner_text().split())
                assert rows[0]["姓名"] in linked_body and rows[0]["日期"] in linked_body, (
                    "索引中的 HTML 链接未打开对应文档"
                )

                unmatched = list(rows)
                for html_path in html_paths:
                    page.goto(html_path.as_uri())
                    body = " ".join(page.locator("body").inner_text().split())
                    match = next(
                        (
                            row for row in unmatched
                            if row["姓名"] in body and row["日期"] in body
                        ),
                        None,
                    )
                    assert match is not None, f"浏览器未找到文档对应的名单记录：{html_path.name}"
                    unmatched.remove(match)
                    for field in fields:
                        value = " ".join(match[field].split())
                        if value:
                            assert value in body, (
                                f"{html_path.name} 未显示字段 {field}：{value!r}"
                            )
                    assert page.locator("script").count() == 0, (
                        f"{html_path.name} 不应包含可执行脚本"
                    )

                assert not unmatched, f"有 {len(unmatched)} 行名单没有对应的 HTML 文档"
            finally:
                browser.close()
    except Exception as error:
        message = str(error)
        if "Executable doesn't exist" in message or "browserType.launch" in message:
            print(f"浏览器验证跳过：Chromium 不可用（{error}）；静态 HTML 检查已完成。")
            return False
        raise

    assert not requests, f"断网浏览时出现外部请求：{requests}"
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, help="保留生成文件的目录；默认使用并清理临时目录"
    )
    args = parser.parse_args()

    assert TEMPLATE.is_file() and ROSTER.is_file(), "缺少 template_merge 示例文件"
    original_template = TEMPLATE.read_bytes()
    original_roster = ROSTER.read_bytes()
    rows, line_numbers = _read_roster()
    assert len(rows) == 10, f"示例名单应有 10 行，实际为 {len(rows)} 行"
    assert {"姓名", "日期"}.issubset(rows[0]), "示例名单必须包含姓名和日期字段"
    fields = {
        match.group(1).strip()
        for match in PLACEHOLDER.finditer(TEMPLATE.read_text(encoding="utf-8"))
    }
    assert fields.issubset(rows[0]), f"示例模板字段缺少 CSV 列：{fields - set(rows[0])}"

    help_result = _command("merge", "--help")
    assert help_result.returncode == 0, help_result.stderr
    assert "用法：" in help_result.stdout and "--preview" in help_result.stdout

    if args.out:
        output = args.out.resolve()
        output.mkdir(parents=True, exist_ok=True)
        temporary_context = None
    else:
        temporary_context = tempfile.TemporaryDirectory(
            prefix="doc-forge-merge-smoke-", dir=ROOT
        )
        output = Path(temporary_context.name) / "生成结果"

    try:
        preview_result = _command(
            "merge", TEMPLATE, ROSTER, "--name-field", "姓名",
            "--preview", str(line_numbers[0]),
        )
        assert preview_result.returncode == 0, preview_result.stderr
        preview = preview_result.stdout
        assert rows[0]["姓名"] in preview and rows[0]["日期"] in preview
        assert not (output / "预览不应生成").exists(), "预览不应写入输出"

        result = _command(
            "merge", TEMPLATE, ROSTER, "--out", output,
            "--name-field", "姓名",
        )
        assert result.returncode == 0, result.stderr or result.stdout
        index = output / "index.html"
        markdown_paths = sorted(output.glob("*.md"))
        html_paths = sorted(path for path in output.glob("*.html") if path != index)
        assert index.is_file(), "缺少可点击索引页"
        assert len(markdown_paths) == len(html_paths) == 10, (
            f"应生成 10 份 Markdown 和 HTML，实际为 {len(markdown_paths)} / {len(html_paths)}"
        )
        assert not list(output.glob("*.css")) and not list(output.glob("*.js")), (
            "文档应为内嵌资源的离线 HTML"
        )

        # Verify all template fields in each Markdown and HTML document against the CSV.
        unmatched = list(rows)
        for html_path in html_paths:
            html_text = html_path.read_text(encoding="utf-8")
            markdown_path = html_path.with_suffix(".md")
            assert markdown_path.is_file(), f"缺少配套 Markdown：{markdown_path.name}"
            markdown_text = markdown_path.read_text(encoding="utf-8")
            visible_html = " ".join(
                html.unescape(re.sub(r"<[^>]*>", " ", html_text)).split()
            )
            row = next(
                (item for item in unmatched if item["姓名"] in markdown_text), None
            )
            assert row is not None, f"无法将输出与名单关联：{markdown_path.name}"
            unmatched.remove(row)
            assert row["日期"] in markdown_text, f"Markdown 日期不符：{markdown_path.name}"
            for field in fields:
                value = " ".join(row[field].split())
                assert value in visible_html, (
                    f"{html_path.name} 未显示字段 {field}：{value!r}"
                )
        assert not unmatched, f"有 {len(unmatched)} 行名单没有对应文档"
        special_html = (output / next(
            path.name for path in html_paths
            if "许岚" in path.with_suffix(".md").read_text(encoding="utf-8")
        )).read_text(encoding="utf-8")
        assert html.escape("<东门>", quote=False) in special_html, (
            "尖括号字段没有作为转义文本写入 HTML"
        )
        assert "&amp; 标记" in special_html, "& 字段没有作为转义文本写入 HTML"

        _validate_invalid_inputs(output.parent, sorted(fields))
        _validate_input_overwrite(output.parent)
        browser_passed = _browser_check(index, html_paths, rows, fields)
        assert TEMPLATE.read_bytes() == original_template, "源模板被修改"
        assert ROSTER.read_bytes() == original_roster, "源 CSV 被修改"
        browser_status = "浏览器断网验证通过" if browser_passed else "浏览器未运行"
        print(
            f"冒烟验证通过：中文帮助、单行预览、10 份 Markdown/HTML、姓名日期与模板内容、"
            f"缺失字段/重名行号、输入覆盖保护；{browser_status}。"
        )
        print(f"生成目录：{output}")
    finally:
        if temporary_context is not None:
            temporary_context.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
