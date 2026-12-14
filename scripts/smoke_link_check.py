#!/usr/bin/env python3
"""Exercise the installed doc-forge link-audit command end to end."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path


INDEX = """# Link Check Index

[Guide](guide.md)
[Installation](guide.md#installation)
[This document](#link-check-index)
"""
GUIDE = """# Guide

## Installation

The guide target exists and has the requested heading.
"""


def _find_cli() -> str:
    executable = shutil.which("doc-forge")
    if executable is not None:
        return executable

    executable_name = "doc-forge.exe" if sys.platform == "win32" else "doc-forge"
    bin_directory = "Scripts" if sys.platform == "win32" else "bin"
    project_root = Path(__file__).resolve().parents[1]
    candidates = [Path(sysconfig.get_path("scripts")) / executable_name]
    configured_environment = os.environ.get("UV_PROJECT_ENVIRONMENT")
    if configured_environment:
        project_environment = Path(configured_environment)
        if not project_environment.is_absolute():
            project_environment = project_root / project_environment
        candidates.append(project_environment / bin_directory / executable_name)
    candidates.append(project_root / ".venv" / bin_directory / executable_name)

    for candidate in candidates:
        if candidate.is_file() and (sys.platform == "win32" or os.access(candidate, os.X_OK)):
            return str(candidate)
    raise RuntimeError(
        "找不到已安装的 doc-forge 命令。请完成项目安装，并将其可执行文件加入 PATH，"
        "或激活项目虚拟环境后重试。"
    )


def _run_audit(executable: str, documents: Path, *options: str) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [executable, "link-audit", str(documents), *options],
        cwd=documents.parent,
        capture_output=True,
        encoding="utf-8",
        text=True,
        check=False,
    )
    output = result.stdout + result.stderr
    if output:
        print(output, end="")
    return result


def _require_exit_code(result: subprocess.CompletedProcess[str], expected: int, description: str) -> None:
    if result.returncode != expected:
        raise RuntimeError(
            f"{description}应返回 {expected}，实际为 {result.returncode}：\n"
            f"{result.stdout}{result.stderr}"
        )


def main() -> int:
    executable = _find_cli()
    temporary_path: Path | None = None

    with tempfile.TemporaryDirectory(prefix="doc-forge-link-check-") as temporary:
        temporary_path = Path(temporary)
        index = temporary_path / "index.md"
        guide = temporary_path / "guide.md"
        index.write_text(INDEX, encoding="utf-8")
        guide.write_text(GUIDE, encoding="utf-8")

        valid = _run_audit(executable, temporary_path, "--format", "json")
        _require_exit_code(valid, 0, "全部有效链接的检查")
        try:
            valid_links = json.loads(valid.stdout)
        except json.JSONDecodeError as error:
            raise RuntimeError(f"有效链接检查没有输出合法 JSON：{valid.stdout}") from error
        expected_links = {
            "guide.md": None,
            "guide.md#installation": None,
            "#link-check-index": None,
        }
        actual_links = {item["url"]: item["reason"] for item in valid_links}
        if actual_links != expected_links:
            raise RuntimeError(f"有效链接检查结果不符合预期：{actual_links}")
        print("PASS 有效文件链接和标题锚点返回退出码 0")

        index.write_text(
            INDEX
            + "\n[Missing file](missing.md)\n"
            + "[Missing anchor](guide.md#missing-section)\n",
            encoding="utf-8",
        )
        broken = _run_audit(executable, temporary_path)
        _require_exit_code(broken, 1, "包含失效链接的检查")
        broken_output = broken.stdout + broken.stderr
        for expected in ("missing.md", "目标文件不存在", "guide.md#missing-section", "标题锚点不存在"):
            if expected not in broken_output:
                raise RuntimeError(f"失效链接报告缺少 {expected!r}：\n{broken_output}")
        print("PASS 失效文件链接和标题锚点返回退出码 1")

        index.write_text(INDEX, encoding="utf-8")
        repaired = _run_audit(executable, temporary_path)
        _require_exit_code(repaired, 0, "修复后的检查")
        print("PASS 修复后的检查返回退出码 0")

    if temporary_path is not None and temporary_path.exists():
        raise RuntimeError(f"临时目录未清理：{temporary_path}")
    print("链接审计端到端冒烟验证通过，临时文件已清理。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
