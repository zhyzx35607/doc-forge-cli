from __future__ import annotations

import csv
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

import pytest

from doc_forge import cli


def _write_inputs(directory: Path, rows: list[dict[str, str]]) -> tuple[Path, Path]:
    template = directory / "邀请模板.md"
    template.write_text(
        "# {{姓名}}，欢迎参加\n\n日期：{{日期}}\n\n{{内容}}\n",
        encoding="utf-8",
    )
    roster = directory / "名单.csv"
    with roster.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=["姓名", "日期", "内容"])
        writer.writeheader()
        writer.writerows(rows)
    return template, roster


def test_merge_previews_and_generates_ten_offline_documents(tmp_path: Path, capsys) -> None:
    rows = [
        {"姓名": f"来宾{i}", "日期": "2027年5月20日", "内容": f"活动内容 {i}"}
        for i in range(1, 11)
    ]
    rows[0]["内容"] = '请查看 <script>alert("原样显示")</script> 与 {{姓名}}。\n欢迎携伴参加。'
    template, roster = _write_inputs(tmp_path, rows)
    original_template = template.read_bytes()
    original_roster = roster.read_bytes()
    output = tmp_path / "生成结果"

    result = cli.main([
        "merge", str(template), str(roster), "--name-field", "姓名", "--preview", "2",
    ])

    preview = capsys.readouterr().out
    assert result == 0
    assert "来宾1" in preview
    assert "2027年5月20日" in preview
    assert r"\{\{姓名\}\}" in preview  # CSV placeholders remain ordinary field text.
    assert "欢迎携伴参加。" in preview

    result = cli.main([
        "merge", str(template), str(roster), "--out", str(output), "--name-field", "姓名",
    ])

    assert result == 0
    assert (output / "index.html").is_file()
    markdown_files = sorted(output.glob("*.md"))
    html_files = sorted(output.glob("*.html"))
    assert len(markdown_files) == 10
    assert len(html_files) == 11  # Ten standalone documents and the index.
    index_html = (output / "index.html").read_text(encoding="utf-8")
    html_targets = [path for path in html_files if path.name != "index.html"]
    assert all(quote(path.name, safe="") in index_html for path in html_targets)
    assert "来宾1（HTML）" in index_html
    for index, row in enumerate(rows, start=1):
        markdown = next(path for path in markdown_files if row["姓名"] in path.read_text(encoding="utf-8"))
        assert row["日期"] in markdown.read_text(encoding="utf-8")
        markdown_text = markdown.read_text(encoding="utf-8")
        if index == 1:
            assert "请查看" in markdown_text
        else:
            assert row["内容"].splitlines()[0] in markdown_text
        html = markdown.with_suffix(".html").read_text(encoding="utf-8")
        assert row["姓名"] in html
        assert row["日期"] in html
        if index == 1:
            assert "欢迎携伴参加。" in html
            assert "<script>alert" not in html
            assert "&lt;script&gt;" in html
            assert "{{姓名}}" in html
    generated_files = {path.name: path.read_bytes() for path in output.iterdir()}
    assert cli.main([
        "merge", str(template), str(roster), "--out", str(output), "--name-field", "姓名",
    ]) == 0
    assert {path.name: path.read_bytes() for path in output.iterdir()} == generated_files
    assert template.read_bytes() == original_template
    assert roster.read_bytes() == original_roster


@pytest.mark.parametrize("input_kind", ["template", "CSV"])
@pytest.mark.parametrize("hard_link", [False, True])
def test_merge_refuses_to_overwrite_either_input(
    tmp_path: Path, input_kind: str, hard_link: bool
) -> None:
    template, roster = _write_inputs(
        tmp_path,
        [{"姓名": "来宾1", "日期": "2027年5月20日", "内容": "活动内容"}],
    )
    collision = tmp_path / "doc-来宾1.md"
    if hard_link:
        collision.hardlink_to(template if input_kind == "template" else roster)
    elif input_kind == "template":
        template.rename(collision)
        template = collision
    else:
        roster.rename(collision)
        roster = collision
    original = collision.read_bytes()

    with pytest.raises(SystemExit) as error:
        cli.main([
            "merge", str(template), str(roster), "--out", str(tmp_path), "--name-field", "姓名",
        ])

    assert error.value.code == 2
    assert collision.read_bytes() == original
    assert not (tmp_path / "doc-来宾1.html").exists()
    assert not (tmp_path / "index.html").exists()


@pytest.mark.parametrize("names", [("Alice", "alice"), ("ＣＡＦÉ", "cafe\u0301")])
def test_merge_reports_normalized_duplicate_names_with_csv_lines(
    tmp_path: Path, capsys, names: tuple[str, str]
) -> None:
    template, roster = _write_inputs(tmp_path, [
        {"姓名": names[0], "日期": "2027年5月20日", "内容": "第一行\n第二行"},
        {"姓名": names[1], "日期": "2027年5月21日", "内容": "活动内容"},
    ])
    output = tmp_path / "输出"

    result = cli.main([
        "merge", str(template), str(roster), "--out", str(output), "--name-field", "姓名",
    ])

    assert result == 2
    diagnostic = capsys.readouterr().out
    assert "重复" in diagnostic and "第 2、4 行" in diagnostic
    assert not output.exists()


@pytest.mark.parametrize(
    ("headers", "rows", "template_text", "message"),
    [
        (
            ["姓名"],
            [{"姓名": "林青"}],
            "# {{姓名}}\n\n{{日期}}\n",
            "日期",
        ),
        (
            ["姓名", "日期"],
            [
                {"姓名": "林青", "日期": "2027年5月20日"},
                {"姓名": "林青", "日期": "2027年5月21日"},
            ],
            "# {{姓名}}\n\n{{日期}}\n",
            "2",
        ),
    ],
)
def test_merge_reports_missing_fields_or_duplicate_names_before_writing(
    tmp_path: Path, capsys, headers, rows, template_text, message
) -> None:
    template = tmp_path / "模板.md"
    template.write_text(template_text, encoding="utf-8")
    roster = tmp_path / "名单.csv"
    with roster.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)
    output = tmp_path / "输出"

    result = cli.main([
        "merge", str(template), str(roster), "--out", str(output), "--name-field", "姓名",
    ])

    assert result == 2
    diagnostic = capsys.readouterr().out
    assert message in diagnostic
    if message == "2":
        assert "3" in diagnostic
    assert not output.exists()


def test_merge_preview_reports_missing_template_fields_with_line_numbers(
    tmp_path: Path, capsys
) -> None:
    template = tmp_path / "模板.md"
    template.write_text("# {{姓名}}\n\n{{缺失}}\n再次填写 {{缺失}}\n", encoding="utf-8")
    roster = tmp_path / "名单.csv"
    with roster.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=["姓名"])
        writer.writeheader()
        writer.writerow({"姓名": "林青"})

    result = cli.main(["merge", str(template), str(roster), "--preview", "2"])

    assert result == 2
    assert "缺失：模板第 3、4 行" in capsys.readouterr().out


def test_merge_keeps_values_plain_inside_inline_and_fenced_code(tmp_path: Path, capsys) -> None:
    template = tmp_path / "模板.md"
    template.write_text(
        "正文：{{内容}}\n\n行内代码：`{{内容}}`\n\n```text\n{{内容}}\n```\n",
        encoding="utf-8",
    )
    roster = tmp_path / "名单.csv"
    with roster.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=["内容"])
        writer.writeheader()
        writer.writerow({"内容": "a_b & <新> {{字段}}"})

    result = cli.main(["merge", str(template), str(roster), "--preview", "2"])

    preview = capsys.readouterr().out
    assert result == 0
    assert r"正文：a\_b \& \<新\> \{\{字段\}\}" in preview
    assert "行内代码：`a_b & <新> {{字段}}`" in preview
    assert "```text\na_b & <新> {{字段}}\n```" in preview


def test_code_values_cannot_escape_into_markdown_or_html_elements(
    tmp_path: Path, capsys
) -> None:
    template = tmp_path / "模板.md"
    template.write_text(
        "# 正式标题\n\n行内代码：`{{内容}}`\n\n```text\n{{内容}}\n```\n",
        encoding="utf-8",
    )
    roster = tmp_path / "名单.csv"
    payload = (
        "普通文本\n```\n# 注入标题\n"
        "[注入链接](https://example.invalid)\n<script>alert(1)</script> &"
    )
    with roster.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=["姓名", "内容"])
        writer.writeheader()
        writer.writerow({"姓名": "林青", "内容": payload})
    output = tmp_path / "生成结果"

    assert cli.main([
        "merge", str(template), str(roster), "--out", str(output), "--name-field", "姓名",
    ]) == 0
    capsys.readouterr()

    class ParsedDocument(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=True)
            self.tags: list[str] = []
            self.text: list[str] = []

        def handle_starttag(self, tag: str, _attrs) -> None:
            self.tags.append(tag)

        def handle_data(self, data: str) -> None:
            self.text.append(data)

    document = ParsedDocument()
    document.feed((output / "doc-林青.html").read_text(encoding="utf-8"))
    assert document.tags.count("h1") == 1
    assert not {"h2", "h3", "a", "script"}.intersection(document.tags)
    rendered_text = " ".join(document.text)
    assert "# 注入标题" in rendered_text
    assert "[注入链接](https://example.invalid)" in rendered_text
    assert "<script>alert(1)</script> &" in rendered_text


def test_unclosed_fence_grows_around_csv_closer(tmp_path: Path, capsys) -> None:
    template = tmp_path / "模板.md"
    template.write_text("# 正式标题\n\n```text\n{{内容}}", encoding="utf-8")
    roster = tmp_path / "名单.csv"
    with roster.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=["姓名", "内容"])
        writer.writeheader()
        writer.writerow({"姓名": "林青", "内容": "普通文本\n```\n# 注入标题"})
    output = tmp_path / "生成结果"

    assert cli.main([
        "merge", str(template), str(roster), "--out", str(output), "--name-field", "姓名",
    ]) == 0
    capsys.readouterr()

    markdown = (output / "doc-林青.md").read_text(encoding="utf-8")
    html_document = (output / "doc-林青.html").read_text(encoding="utf-8")
    assert "````text\n普通文本\n```\n# 注入标题" in markdown
    assert html_document.count("<h1>") == 1
    assert "# 注入标题" in html_document


def test_merge_help_is_available_in_chinese(capsys) -> None:
    with pytest.raises(SystemExit) as error:
        cli.main(["merge", "--help"])

    assert error.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：" in help_text
    assert "预览" in help_text
    assert "CSV" in help_text
