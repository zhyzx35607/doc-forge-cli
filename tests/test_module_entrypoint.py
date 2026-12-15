from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def run_module(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "doc_forge", *arguments],
        cwd=REPOSITORY_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def test_module_entrypoint_shows_help() -> None:
    result = run_module("--help")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "用法：doc-forge" in result.stdout
    assert "link-audit" in result.stdout


def test_module_entrypoint_exports_markdown_link_audit_report(tmp_path: Path) -> None:
    source = tmp_path / "docs"
    source.mkdir()
    (source / "index.md").write_text(
        "# Links\n\n[Missing page](missing.md)\n",
        encoding="utf-8",
    )
    report = tmp_path / "reports" / "link-audit.md"

    result = run_module(
        "link-audit",
        str(source),
        "--format",
        "markdown",
        "--output",
        str(report),
    )

    assert result.returncode == 1, result.stdout + result.stderr
    markdown = report.read_text(encoding="utf-8")
    assert "# Markdown 链接检查报告" in markdown
    assert (
        "| `index.md` | 3 | Missing page | `missing.md` | 失效 | 目标文件不存在 |"
        in markdown
    )
