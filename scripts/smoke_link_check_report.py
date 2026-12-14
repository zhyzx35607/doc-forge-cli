#!/usr/bin/env python3
"""Smoke-test Markdown link-audit report export end to end."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _run_audit(source: Path, report: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge",
            "link-audit",
            str(source),
            "--format",
            "markdown",
            "--output",
            str(report),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _require_exit_code(
    result: subprocess.CompletedProcess[str], expected: int, description: str
) -> None:
    if result.returncode != expected:
        raise RuntimeError(
            f"{description}应返回退出码 {expected}，实际为 {result.returncode}：\n"
            f"{result.stdout}{result.stderr}"
        )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="doc-forge-link-report-") as temporary:
        work = Path(temporary)
        source = work / "docs"
        source.mkdir()
        (source / "guide.md").write_text("# Guide\n", encoding="utf-8")
        index = source / "index.md"
        index.write_text("# Link Check\n\n[Valid](guide.md)\n", encoding="utf-8")
        report = work / "link-check.md"

        valid = _run_audit(source, report)
        _require_exit_code(valid, 0, "有效本地链接检查")
        if not report.is_file():
            raise RuntimeError("有效链接检查没有导出 Markdown 报告")

        index.write_text(
            "# Link Check\n\n[Valid](guide.md)\n\n[Broken](missing.md)\n",
            encoding="utf-8",
        )
        broken = _run_audit(source, report)
        _require_exit_code(broken, 1, "包含失效链接的检查")

        markdown_report = report.read_text(encoding="utf-8")
        expected_report_entries = (
            "| `index.md` | 5 | `missing.md` | 目标文件不存在 |",
            "发现 1 个失效链接",
        )
        for expected in expected_report_entries:
            if expected not in markdown_report:
                raise RuntimeError(f"Markdown 报告缺少 {expected!r}：\n{markdown_report}")

    print("PASS Markdown 报告包含失效链接路径、行号、目标和原因；退出码为 0/1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
