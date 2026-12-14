#!/usr/bin/env python3
"""Exercise heading-audit through the installed Python module entry point."""

from __future__ import annotations

import shlex
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _run_audit(source: Path) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "doc_forge", "heading-audit", str(source)]
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )

    print(f"$ {shlex.join(command)}")
    print("stdout:")
    if result.stdout:
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    else:
        print("<empty>")
    print("stderr:")
    if result.stderr:
        print(result.stderr, end="" if result.stderr.endswith("\n") else "\n")
    else:
        print("<empty>")
    print(f"exit code: {result.returncode}")
    return result


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _require_report_line(report: str, path: str, expected: str) -> None:
    matching_lines = [
        line
        for line in report.splitlines()
        if path in line and expected in line
    ]
    _require(
        bool(matching_lines),
        f"报告中缺少 {path!r} 与 {expected!r} 同行的条目：\n{report}",
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="doc-forge-heading-audit-") as temporary:
        work = Path(temporary)
        conflicts = work / "conflicts"
        clean = work / "clean"
        repeated = conflicts / "guides" / "repeated.md"
        collisions = conflicts / "reference" / "collisions.md"
        clean_document = clean / "guide.md"

        repeated.parent.mkdir(parents=True)
        collisions.parent.mkdir(parents=True)
        clean.mkdir()
        repeated.write_text(
            "# Guide\n## Repeat\n\nA paragraph.\n## Repeat\n",
            encoding="utf-8",
        )
        collisions.write_text(
            "# Anchors\n## Alpha Beta\n## Alpha! Beta\n",
            encoding="utf-8",
        )
        clean_document.write_text(
            "# Clean Guide\n## First Section\n## Second Section\n",
            encoding="utf-8",
        )

        conflict_result = _run_audit(conflicts)
        _require(
            conflict_result.returncode == 1,
            f"包含冲突的标题检查应返回 1，实际返回 {conflict_result.returncode}",
        )
        conflict_report = conflict_result.stdout
        _require_report_line(
            conflict_report,
            "guides/repeated.md",
            "重复标题 `Repeat`，锚点 `repeat`，位于 `guides/repeated.md` 第 2、5 行。",
        )
        _require_report_line(
            conflict_report,
            "reference/collisions.md",
            "潜在锚点冲突",
        )
        _require_report_line(
            conflict_report,
            "reference/collisions.md",
            "第 2 行。",
        )
        _require_report_line(
            conflict_report,
            "reference/collisions.md",
            "第 3 行。",
        )
        _require(
            str(conflicts) not in conflict_report,
            "冲突报告应使用相对于文档目录的路径",
        )
        print("PASS 重复标题与锚点冲突报告包含相对路径和准确行号")

        clean_result = _run_audit(clean)
        _require(
            clean_result.returncode == 0,
            f"无冲突的标题检查应返回 0，实际返回 {clean_result.returncode}",
        )
        _require(
            "未发现重复标题或潜在锚点冲突。" in clean_result.stdout,
            f"无冲突报告缺少无冲突结果：\n{clean_result.stdout}",
        )
        print("PASS 无冲突目录返回 0 并报告未发现冲突")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
