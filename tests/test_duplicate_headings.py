from __future__ import annotations

from pathlib import Path

from doc_forge import cli
from doc_forge.duplicate_headings import (
    render_duplicate_heading_report,
    scan_duplicate_headings,
)


def test_scan_reports_duplicate_lines_and_distinct_titles_with_the_same_anchor(
    tmp_path: Path,
) -> None:
    source = tmp_path / "文档"
    guide = source / "guides" / "setup.md"
    guide.parent.mkdir(parents=True)
    guide.write_text(
        "# 指南\n\n"
        "## 安装\n\n"
        "```markdown\n"
        "## 安装\n"
        "## Résumé\n"
        "```\n\n"
        "## 安装\n\n"
        "## Résumé\n\n"
        "## Resume\n",
        encoding="utf-8",
    )

    conflicts = scan_duplicate_headings(source)

    assert [
        (conflict.path, conflict.title, conflict.anchor, conflict.lines, conflict.kind)
        for conflict in conflicts
    ] == [
        ("guides/setup.md", "安装", "安装", (3, 10), "duplicate_heading"),
        (
            "guides/setup.md",
            "Résumé",
            "resume",
            (12,),
            "possible_anchor_conflict",
        ),
        (
            "guides/setup.md",
            "Resume",
            "resume",
            (14,),
            "possible_anchor_conflict",
        ),
    ]

    report = render_duplicate_heading_report(conflicts)
    assert "重复标题 `安装`，锚点 `安装`，位于 `guides/setup.md` 第 3、10 行。" in report
    assert "潜在锚点冲突 `Résumé`，锚点 `resume`，位于 `guides/setup.md` 第 12 行。" in report
    assert "潜在锚点冲突 `Resume`，锚点 `resume`，位于 `guides/setup.md` 第 14 行。" in report


def test_heading_audit_cli_writes_report_and_returns_one_when_findings_exist(
    tmp_path: Path, capsys
) -> None:
    source = tmp_path / "文档"
    guide = source / "guides" / "setup.md"
    guide.parent.mkdir(parents=True)
    guide.write_text("# 指南\n\n## 安装\n\n## 安装\n", encoding="utf-8")
    output = tmp_path / "报告" / "标题检查.md"

    result = cli.main(["heading-audit", str(source), "--out", str(output)])

    assert result == 1
    assert f"已保存重复标题报告：{output.resolve()}" in capsys.readouterr().out
    report = output.read_text(encoding="utf-8")
    assert "guides/setup.md" in report
    assert "重复标题 `安装`" in report
    assert "第 3、5 行" in report


def test_heading_audit_cli_reports_no_conflicts_and_returns_zero(
    tmp_path: Path, capsys
) -> None:
    source = tmp_path / "空文档"
    source.mkdir()

    result = cli.main(["heading-audit", str(source)])

    assert result == 0
    output = capsys.readouterr().out
    assert "未发现重复标题或潜在锚点冲突。" in output
