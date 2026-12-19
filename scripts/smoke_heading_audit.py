#!/usr/bin/env python3
"""Exercise the heading-audit CLI with temporary Markdown documents."""

from __future__ import annotations

import shlex
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "doc_forge"]


def _run_audit(source: Path) -> subprocess.CompletedProcess[str]:
    command = [*CLI, "heading-audit", str(source)]
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        text=True,
        check=False,
    )

    print(f"$ {shlex.join(command)}")
    output = result.stdout + result.stderr
    if output:
        print(output, end="" if output.endswith("\n") else "\n")
    else:
        print("<empty>")
    print(f"退出状态：{result.returncode}")
    return result


def _output(result: subprocess.CompletedProcess[str]) -> str:
    return result.stdout + result.stderr


def _require(condition: bool, message: str, result: subprocess.CompletedProcess[str]) -> None:
    if not condition:
        raise RuntimeError(f"{message}\n{_output(result)}")


def main() -> int:
    temporary_path: Path | None = None
    with tempfile.TemporaryDirectory(prefix="doc-forge-heading-audit-") as temporary:
        temporary_path = Path(temporary)
        documents = temporary_path / "docs"
        documents.mkdir()
        normal = documents / "normal.md"
        jump = documents / "jump.md"
        duplicate = documents / "duplicate.md"

        normal.write_text(
            "# Normal\n\n## Setup\n\n### Details\n",
            encoding="utf-8",
        )
        jump.write_text(
            "# Jump\n\n### Missing second level\n",
            encoding="utf-8",
        )
        duplicate.write_text(
            "# Duplicate\n\n## Repeat\n\n## Repeat\n",
            encoding="utf-8",
        )

        directory_result = _run_audit(documents)
        directory_output = _output(directory_result)
        _require(
            directory_result.returncode == 1,
            f"包含跳级和重复标题的目录检查应返回 1，实际为 {directory_result.returncode}",
            directory_result,
        )
        expected_findings = (
            ("jump.md", "跳级标题", "第 3 行"),
            ("duplicate.md", "重复标题", "第 3、5 行"),
        )
        for path, issue_type, line_number in expected_findings:
            _require(
                path in directory_output
                and issue_type in directory_output
                and line_number in directory_output,
                f"目录检查输出缺少 {path} 的 {issue_type} 或行号 {line_number}",
                directory_result,
            )
        print("PASS 目录检查报告了跳级与重复标题的类型、相对路径和行号")

        file_result = _run_audit(normal)
        _require(
            file_result.returncode == 0,
            f"正常 Markdown 文件检查应返回 0，实际为 {file_result.returncode}",
            file_result,
        )
        _require(
            "未发现" in _output(file_result),
            "正常 Markdown 文件检查缺少未发现问题的提示",
            file_result,
        )
        print("PASS 单文件检查返回 0")

        jump.write_text(
            "# Jump\n\n## Added second level\n\n### Details\n",
            encoding="utf-8",
        )
        duplicate.write_text(
            "# Duplicate\n\n## Repeat\n\n## Distinct section\n",
            encoding="utf-8",
        )
        repaired_result = _run_audit(documents)
        _require(
            repaired_result.returncode == 0,
            f"修复后的目录检查应返回 0，实际为 {repaired_result.returncode}",
            repaired_result,
        )
        _require(
            "未发现" in _output(repaired_result),
            "修复后的目录检查缺少未发现问题的提示",
            repaired_result,
        )
        print("PASS 修复后的目录检查返回 0")

    if temporary_path is not None and temporary_path.exists():
        raise RuntimeError(f"临时目录未清理：{temporary_path}")
    print("标题审计端到端冒烟验证通过，临时文件已清理。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
