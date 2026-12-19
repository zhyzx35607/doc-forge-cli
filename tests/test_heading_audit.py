from __future__ import annotations

from pathlib import Path

from doc_forge import cli
from doc_forge.duplicate_headings import (
    HeadingIssue,
    render_heading_audit_report,
    scan_heading_issues,
)


def test_scan_heading_issues_accepts_a_single_file_and_reports_level_jumps(
    tmp_path: Path,
) -> None:
    source = tmp_path / "guide.md"
    source.write_text(
        "# Guide\n\n"
        "### Deep section\n\n"
        "正文。\n",
        encoding="utf-8",
    )

    issues = scan_heading_issues(source)

    assert issues == [
        HeadingIssue(
            path="guide.md",
            title="Deep section",
            line=3,
            kind="heading_level_jump",
            level=3,
            previous_level=1,
            previous_line=1,
            lines=(3,),
            anchor="deep-section",
        )
    ]


def test_scan_heading_issues_ignores_valid_heading_sequence_and_code_blocks(
    tmp_path: Path,
) -> None:
    source = tmp_path / "valid.md"
    source.write_text(
        "# Guide\n\n"
        "## Setup\n\n"
        "### Details\n\n"
        "## Reference\n\n"
        "```markdown\n"
        "#### This is code, not a heading\n"
        "```\n",
        encoding="utf-8",
    )

    assert scan_heading_issues(source) == []


def test_scan_heading_issues_reports_duplicate_titles_with_source_lines(
    tmp_path: Path,
) -> None:
    source = tmp_path / "duplicate.md"
    source.write_text(
        "# Guide\n\n"
        "## Install\n\n"
        "## Install\n",
        encoding="utf-8",
    )

    issues = scan_heading_issues(source)

    duplicate_issues = [issue for issue in issues if issue.kind == "duplicate_heading"]
    assert len(duplicate_issues) == 1
    duplicate = duplicate_issues[0]
    assert duplicate.path == "duplicate.md"
    assert duplicate.title == "Install"
    assert duplicate.line == 3
    assert duplicate.lines == (3, 5)
    assert duplicate.level == 2


def test_scan_heading_issues_recurses_directories_and_keeps_relative_paths(
    tmp_path: Path,
) -> None:
    source = tmp_path / "docs"
    nested = source / "reference"
    nested.mkdir(parents=True)
    (source / "index.md").write_text("# Home\n\n## Start\n", encoding="utf-8")
    (nested / "api.md").write_text(
        "# API\n\n### Endpoints\n", encoding="utf-8"
    )
    (source / "ignored.txt").write_text("# Not Markdown\n", encoding="utf-8")

    issues = scan_heading_issues(source)

    assert [(issue.path, issue.title, issue.line, issue.kind) for issue in issues] == [
        ("reference/api.md", "Endpoints", 3, "heading_level_jump")
    ]


def test_heading_audit_cli_accepts_single_file_writes_report_and_returns_one(
    tmp_path: Path, capsys
) -> None:
    source = tmp_path / "guide.md"
    source.write_text("# Guide\n\n### Deep section\n", encoding="utf-8")
    output = tmp_path / "reports" / "headings.md"

    result = cli.main(["heading-audit", str(source), "--out", str(output)])

    assert result == 1
    stdout = capsys.readouterr().out
    assert f"已保存标题检查报告：{output.resolve()}" in stdout
    report = output.read_text(encoding="utf-8")
    assert "guide.md" in report
    assert "Deep section" in report
    assert "第 3 行" in report
    assert "跳级标题" in report


def test_heading_audit_cli_returns_zero_for_valid_directory(
    tmp_path: Path, capsys
) -> None:
    source = tmp_path / "docs"
    source.mkdir()
    (source / "guide.md").write_text(
        "# Guide\n\n## Setup\n\n### Details\n", encoding="utf-8"
    )

    result = cli.main(["heading-audit", str(source)])

    assert result == 0
    output = capsys.readouterr().out
    assert "未发现" in output


def test_render_heading_audit_report_includes_jump_and_duplicate_diagnostics() -> None:
    report = render_heading_audit_report(
        [
            HeadingIssue(
                path="guide.md",
                title="Deep section",
                line=3,
                kind="heading_level_jump",
                level=3,
                previous_level=1,
                previous_line=1,
            ),
            HeadingIssue(
                path="guide.md",
                title="Install",
                line=5,
                kind="duplicate_heading",
                level=2,
                lines=(5, 7),
            ),
        ]
    )

    assert "跳级标题" in report
    assert "Deep section" in report
    assert "第 3 行" in report
    assert "重复标题" in report
    assert "Install" in report
    assert "第 5、7 行" in report
