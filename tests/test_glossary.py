from __future__ import annotations

from pathlib import Path

import pytest

from doc_forge import cli
from doc_forge.glossary import render_markdown, render_terminal, scan_glossary


def make_handbook(root: Path) -> Path:
    source = root / "文档"
    source.mkdir()
    (source / "guide.md").write_text(
        "# Access Token Guide\n\n"
        "The **Refresh Window** applies to each access token.\n"
        "A refresh window should stay short.\n\n"
        "## Recovery\n\n"
        "Adjust the refresh window after credential renewal.\n"
        "Record each credential rotation.\n",
        encoding="utf-8",
    )
    return source


def test_scan_glossary_discovers_terms_counts_and_links_occurrences(tmp_path: Path) -> None:
    source = make_handbook(tmp_path)

    entries = scan_glossary(source, terms=["credential"])
    terminal = render_terminal(entries)
    markdown = render_markdown(entries)

    for term in ("Access Token Guide", "Refresh Window", "credential"):
        assert term.casefold() in terminal.casefold()
        assert term.casefold() in markdown.casefold()
    assert "Refresh Window（3 次）" in terminal
    assert "guide.md:3" in terminal
    assert "guide.md:4" in terminal
    assert "guide.md:8" in terminal
    assert "guide.md:9" in terminal
    assert "guide.md#L8" in markdown


def test_scan_glossary_finds_chinese_terms_inside_chinese_text(tmp_path: Path) -> None:
    source = tmp_path / "中文文档"
    source.mkdir()
    (source / "发布说明.md").write_text(
        "# 发布流程\n\n发布窗口开始前确认回滚点。发布窗口关闭后记录结果。\n",
        encoding="utf-8",
    )

    entries = scan_glossary(source, terms=["发布窗口", "回滚点"])

    counts = {entry.term: entry.count for entry in entries}
    assert counts["发布窗口"] == 2
    assert counts["回滚点"] == 1


def test_glossary_cli_exports_markdown(tmp_path: Path, capsys) -> None:
    source = make_handbook(tmp_path)
    terms_file = tmp_path / "terms.txt"
    terms_file.write_text("credential\n", encoding="utf-8")
    output = source / "术语表.md"

    result = cli.main([
        "glossary",
        str(source),
        "--terms-file",
        str(terms_file),
        "--term",
        "access token",
        "--out",
        str(output),
    ])

    assert result == 0
    assert output.is_file()
    report = output.read_text(encoding="utf-8")
    assert "guide.md#L8" in report
    assert "credential" in report.casefold()
    assert "access token" in report.casefold()
    assert capsys.readouterr().out


def test_glossary_help_is_in_chinese(capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(["glossary", "--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "doc-forge glossary 文档目录" in help_text
    assert "--terms-file 术语文件" in help_text
    assert "--term 术语" in help_text
    assert "--out 输出文件" in help_text
