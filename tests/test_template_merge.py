from __future__ import annotations

import csv
import html
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

import pytest

from doc_forge import cli


class _VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.text: list[str] = []
        self.tags: list[str] = []

    def handle_data(self, data: str) -> None:
        self.text.append(data)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)


def write_roster(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=["姓名", "日期", "备注"])
        writer.writeheader()
        writer.writerows(rows)


def test_merge_preview_and_generates_offline_documents(tmp_path: Path, capsys) -> None:
    template = tmp_path / "邀请模板.md"
    template.write_text(
        "# {{姓名}}，欢迎参加\n\n活动日期：{{日期}}\n\n{{备注}}\n",
        encoding="utf-8",
    )
    original_template = template.read_bytes()
    roster = tmp_path / "名单.csv"
    rows = [
        {
            "姓名": f"来宾{i:02}",
            "日期": f"2027年05月{i:02}日",
            "备注": "欢迎,朋友\n请带上行程 <指南> & {{姓名}}" if i == 1 else f"第{i}位来宾的活动内容",
        }
        for i in range(1, 11)
    ]
    write_roster(roster, rows)
    original_roster = roster.read_bytes()
    output = tmp_path / "生成结果"

    preview_result = cli.main(
        [
            "merge", str(template), "--csv", str(roster), "--out", str(output),
            "--name-field", "姓名", "--preview", "1",
        ]
    )
    preview = capsys.readouterr().out
    assert preview_result == 0
    assert "来宾01" in preview
    assert "2027年05月01日" in preview
    assert "来宾02" not in preview
    assert "欢迎,朋友  \n请带上行程 &lt;指南&gt; &amp; \\{\\{姓名\\}\\}" in preview

    generated_result = cli.main(
        [
            "merge", str(template), "--csv", str(roster), "--out", str(output),
            "--name-field", "姓名",
        ]
    )
    assert generated_result == 0
    markdown_files = sorted(output.glob("*.md"))
    html_files = sorted(output.glob("*.html"))
    assert len(markdown_files) == 10
    assert len(html_files) == 11  # 十份离线文档和索引页。

    markdown_pages = [page.read_text(encoding="utf-8") for page in markdown_files]
    html_pages = [page.read_text(encoding="utf-8") for page in html_files if page.name != "index.html"]
    for row in rows:
        assert any(row["姓名"] in page and row["日期"] in page for page in markdown_pages)
        assert any(row["姓名"] in page and row["日期"] in page for page in html_pages)
    assert any(
        "欢迎,朋友  \n请带上行程 &lt;指南&gt; &amp; \\{\\{姓名\\}\\}" in page
        for page in markdown_pages
    )
    special_page = next(page for page in html_pages if "来宾01" in page)
    parsed_page = _VisibleText()
    parsed_page.feed(special_page)
    assert "请带上行程 <指南> & {{姓名}}" in "".join(parsed_page.text)
    assert "指南" not in parsed_page.tags
    assert html.escape("<指南> & {{姓名}}", quote=True) in special_page
    index = (output / "index.html").read_text(encoding="utf-8")
    assert "来宾01" in index and "来宾10" in index
    assert 'href="来宾01.html"' in unquote(index)
    assert template.read_bytes() == original_template
    assert roster.read_bytes() == original_roster


def test_merge_reports_missing_column_and_duplicate_output_rows(
    tmp_path: Path, capsys
) -> None:
    template = tmp_path / "邀请模板.md"
    template.write_text("# {{姓名}}\n\n{{缺失字段}}，日期 {{日期}}\n", encoding="utf-8")
    roster = tmp_path / "名单.csv"
    write_roster(
        roster,
        [
            {"姓名": "跨行来宾", "日期": "2027年05月01日", "备注": "第一行\n第二行"},
            {"姓名": "同名来宾", "日期": "2027年05月01日", "备注": "第一行"},
            {"姓名": "同名来宾", "日期": "2027年05月02日", "备注": "第二行"},
        ],
    )
    output = tmp_path / "冲突结果"

    with pytest.raises(SystemExit) as error:
        cli.main(
            [
                "merge", str(template), "--csv", str(roster), "--out", str(output),
                "--name-field", "姓名",
            ]
        )

    message = capsys.readouterr().err
    assert error.value.code == 2
    assert "错误：" in message
    assert "缺失字段" in message
    assert "同名来宾" in message
    assert "第 4 行" in message and "第 5 行" in message
    assert not output.exists() or not list(output.glob("*.md"))
