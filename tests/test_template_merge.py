from __future__ import annotations

import csv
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
        "merge", str(template), str(roster), "--out", str(output),
        "--name-field", "姓名", "--preview", "2",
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
    assert template.read_bytes() == original_template
    assert roster.read_bytes() == original_roster


@pytest.mark.parametrize("input_kind", ["template", "CSV"])
def test_merge_refuses_to_overwrite_either_input(tmp_path: Path, input_kind: str) -> None:
    template, roster = _write_inputs(
        tmp_path,
        [{"姓名": "来宾1", "日期": "2027年5月20日", "内容": "活动内容"}],
    )
    collision = tmp_path / "doc-来宾1.md"
    if input_kind == "template":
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


def test_merge_help_is_available_in_chinese(capsys) -> None:
    with pytest.raises(SystemExit) as error:
        cli.main(["merge", "--help"])

    assert error.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：" in help_text
    assert "预览" in help_text
    assert "CSV" in help_text
