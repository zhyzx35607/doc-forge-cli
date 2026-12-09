from __future__ import annotations

import csv
from pathlib import Path
from urllib.parse import quote

import pytest

from doc_forge import cli


def _write_csv(path: Path, rows: list[dict[str, str]], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def test_merge_previews_and_generates_safe_offline_documents(tmp_path: Path, capsys) -> None:
    template = tmp_path / "邀请模板.md"
    template.write_text(
        "# {{姓名}}，欢迎参加\n\n日期：{{日期}}\n\n{{备注}}\n\n`{{备注}}`\n",
        encoding="utf-8-sig",
    )
    rows = [
        {
            "姓名": "林溪",
            "日期": "2027年5月20日",
            "备注": '请查看 <script>alert("原样显示")</script> 与 {{姓名}}。\n欢迎携伴参加。',
        },
        {"姓名": "周屿", "日期": "2027年5月21日", "备注": "现场提供书签。"},
    ]
    roster = tmp_path / "名单.csv"
    _write_csv(roster, rows, list(rows[0]))
    original_inputs = template.read_bytes(), roster.read_bytes()
    output = tmp_path / "生成结果"

    assert cli.main([
        "merge", str(template), str(roster), "--name-field", "姓名", "--preview", "2",
    ]) == 0
    preview = capsys.readouterr().out
    assert preview.startswith("# 林溪"), "UTF-8 BOM 不应出现在预览内容开头"
    assert "林溪" in preview and "2027年5月20日" in preview
    assert r"\{\{姓名\}\}" in preview and "欢迎携伴参加。" in preview

    assert cli.main([
        "merge", str(template), str(roster), "--out", str(output), "--name-field", "姓名",
    ]) == 0
    markdown = output / "doc-林溪.md"
    html = output / "doc-林溪.html"
    index = output / "index.html"
    assert markdown.is_file() and html.is_file() and index.is_file()
    assert "2027年5月20日" in markdown.read_text(encoding="utf-8")
    rendered_html = html.read_text(encoding="utf-8")
    assert "林溪" in rendered_html and "欢迎携伴参加。" in rendered_html
    assert "&lt;script&gt;" in rendered_html and "<script>alert" not in rendered_html
    assert "{{姓名}}" in rendered_html
    index_text = index.read_text(encoding="utf-8")
    assert f'href="{quote(html.name, safe="")}"' in index_text
    assert original_inputs == (template.read_bytes(), roster.read_bytes())


def test_merge_reports_missing_fields_and_duplicate_names_before_writing(
    tmp_path: Path, capsys
) -> None:
    template = tmp_path / "模板.md"
    template.write_text("# {{姓名}}\n{{日期}}\n{{备注}}\n", encoding="utf-8")
    output = tmp_path / "输出"

    missing_csv = tmp_path / "缺列.csv"
    _write_csv(missing_csv, [{"姓名": "林溪", "日期": "2027年5月20日"}], ["姓名", "日期"])
    assert cli.main([
        "merge", str(template), str(missing_csv), "--out", str(output), "--name-field", "姓名",
    ]) == 2
    missing_message = capsys.readouterr().out
    assert "备注" in missing_message and "模板第 3 行" in missing_message
    assert not output.exists()

    duplicate_csv = tmp_path / "重名.csv"
    rows = [
        {"姓名": "林溪", "日期": "2027年5月20日", "备注": "第一行\n第二行"},
        {"姓名": "林溪", "日期": "2027年5月21日", "备注": "内容"},
    ]
    _write_csv(duplicate_csv, rows, list(rows[0]))
    assert cli.main([
        "merge", str(template), str(duplicate_csv), "--out", str(output), "--name-field", "姓名",
    ]) == 2
    message = capsys.readouterr().out
    assert "重复" in message and "第 2、4 行" in message
    assert not output.exists()


def test_merge_reports_names_colliding_after_filename_sanitizing(
    tmp_path: Path, capsys
) -> None:
    template = tmp_path / "模板.md"
    template.write_text("# {{姓名}}\n", encoding="utf-8")
    roster = tmp_path / "名单.csv"
    _write_csv(roster, [{"姓名": "林/溪"}, {"姓名": "林:溪"}], ["姓名"])
    output = tmp_path / "输出"

    assert cli.main([
        "merge", str(template), str(roster), "--out", str(output), "--name-field", "姓名",
    ]) == 2

    message = capsys.readouterr().out
    assert "doc-林-溪" in message and "第 2、3 行" in message
    assert not output.exists()


@pytest.mark.parametrize("input_kind", ["模板", "CSV"])
def test_merge_never_overwrites_inputs(tmp_path: Path, input_kind: str) -> None:
    folder = tmp_path / input_kind
    folder.mkdir()
    template = folder / ("doc-来宾.md" if input_kind == "模板" else "模板.md")
    template.write_text("# {{姓名}}\n{{日期}}\n", encoding="utf-8")
    roster = folder / ("名单.csv" if input_kind == "模板" else "doc-来宾.html")
    _write_csv(roster, [{"姓名": "来宾", "日期": "2027年5月20日"}], ["姓名", "日期"])
    collision = template if input_kind == "模板" else roster
    original = collision.read_bytes()

    with pytest.raises(SystemExit) as error:
        cli.main([
            "merge", str(template), str(roster), "--out", str(folder), "--name-field", "姓名",
        ])
    assert error.value.code == 2

    assert collision.read_bytes() == original
    assert not (folder / "index.html").exists()
