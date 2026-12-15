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


INDEX = """# Markdown Link Check

[有效指南](guides/guide.md)
[默认忽略的外链](https://example.invalid/guide)
"""
GUIDE = """# Guide

[返回首页](../index.md)
[嵌套文档忽略的外链](https://example.invalid/nested-guide)
"""
SUCCESS_SUMMARY = "链接检查完成，未发现失效链接。"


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


def _run_audit(
    executable: str, documents: Path, *arguments: str
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [executable, "link-audit", str(documents), *arguments],
        cwd=documents.parent,
        capture_output=True,
        encoding="utf-8",
        text=True,
        check=False,
    )
    output = result.stdout + result.stderr
    if output:
        print(output, end="")
    print(f"退出状态：{result.returncode}")
    return result


def _require_exit_code(
    result: subprocess.CompletedProcess[str], expected: int, description: str
) -> None:
    if result.returncode != expected:
        raise RuntimeError(
            f"{description}应返回退出码 {expected}，实际为 {result.returncode}：\n"
            f"{result.stdout}{result.stderr}"
        )


def main() -> int:
    executable = _find_cli()
    temporary_path: Path | None = None

    with tempfile.TemporaryDirectory(prefix="doc-forge-markdown-link-check-") as temporary:
        temporary_path = Path(temporary)
        index = temporary_path / "index.md"
        guide = temporary_path / "guides" / "guide.md"
        guide.parent.mkdir()
        index.write_text(INDEX, encoding="utf-8")
        guide.write_text(GUIDE, encoding="utf-8")

        valid = _run_audit(executable, temporary_path)
        _require_exit_code(valid, 0, "有效相对链接及默认跳过外链的检查")
        if valid.stdout.strip() != SUCCESS_SUMMARY:
            raise RuntimeError(
                f"成功检查没有输出预期摘要 {SUCCESS_SUMMARY!r}：\n"
                f"{valid.stdout}{valid.stderr}"
            )
        print("PASS 有效相对链接和默认跳过的 HTTP 外链返回退出码 0")

        recursive = _run_audit(executable, temporary_path, "--format", "json")
        _require_exit_code(recursive, 0, "递归相对路径检查")
        recursive_links = json.loads(recursive.stdout)
        expected_links = {
            (item["path"], item["url"])
            for item in recursive_links
            if item["reason"] is None
        }
        if expected_links != {
            ("index.md", "guides/guide.md"),
            ("guides/guide.md", "../index.md"),
        }:
            raise RuntimeError(f"递归检查结果不符合预期：{recursive.stdout}")
        if "example.invalid" in recursive.stdout:
            raise RuntimeError(f"默认检查不应报告外部链接：{recursive.stdout}")
        print("PASS 递归相对路径已解析，HTTP 外链未出现在默认 JSON 报告中")

        index.write_text(
            INDEX + "\n[缺失指南](missing.md)\n",
            encoding="utf-8",
        )
        broken = _run_audit(executable, temporary_path)
        _require_exit_code(broken, 1, "包含失效相对链接的检查")
        broken_output = broken.stdout + broken.stderr
        expected_details = (
            "index.md:6",
            "缺失指南",
            "missing.md",
            "目标文件不存在",
        )
        for expected in expected_details:
            if expected not in broken_output:
                raise RuntimeError(f"失效链接报告缺少 {expected!r}：\n{broken_output}")
        print("PASS 失效链接报告包含来源文件、显示文本、行号和目标；退出码为 1")

    if temporary_path is not None and temporary_path.exists():
        raise RuntimeError(f"临时目录未清理：{temporary_path}")
    print("Markdown 链接检查冒烟验证通过，临时文件已清理。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
