#!/usr/bin/env python3
"""使用真实 CLI 验证多份 Markdown 的顺序汇编与可跳转目录。"""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> None:
    executable = shutil.which("doc-forge")
    require(executable is not None, "PATH 中未找到 doc-forge；请先安装项目。")

    temporary_root = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).expanduser()
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="doc-forge-markdown-bundle-", dir=temporary_root) as temporary:
        work = Path(temporary)
        first = work / "第二篇.md"
        second = work / "第一篇.md"
        output = work / "交付" / "汇编手册.md"
        first_content = "# 第二篇\n\n第一份正文：项目目标和范围。\n"
        second_content = "# 第一篇\n\n第二份正文：检查目录与交付结果。\n"
        first.write_text(first_content, encoding="utf-8")
        second.write_text(second_content, encoding="utf-8")
        source_bytes = (first.read_bytes(), second.read_bytes())

        command = [executable, "assemble", str(first), str(second), "--out", str(output), "--yes"]
        print(f"执行命令：{' '.join(command)}", flush=True)
        result = subprocess.run(
            command,
            cwd=work,
            env={**os.environ, "PYTHONUTF8": "1"},
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if result.stdout:
            print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
        if result.stderr:
            print(result.stderr, file=sys.stderr, end="" if result.stderr.endswith("\n") else "\n")
        require(result.returncode == 0, f"doc-forge assemble 退出码为 {result.returncode}。")
        require(output.is_file(), f"未生成输出文件：{output}")

        markdown = output.read_text(encoding="utf-8")
        toc_section = markdown.split("## 目录\n\n", maxsplit=1)[1].split("\n\n", maxsplit=1)[0]
        toc_links = re.findall(r"^- \[([^\]\n]+)\]\((#[^)\n]+)\)$", unquote(toc_section), re.MULTILINE)
        expected_links = [("第二篇", "#第二篇"), ("第一篇", "#第一篇")]
        require(toc_links == expected_links, f"目录顺序或锚点错误：{toc_links}")
        require(markdown.index(first_content.strip()) < markdown.index(second_content.strip()), "正文没有按输入顺序排列。")
        require(markdown.index("第一份正文：项目目标和范围。") < markdown.index("第二份正文：检查目录与交付结果。"), "正文标记顺序错误。")
        require((first.read_bytes(), second.read_bytes()) == source_bytes, "汇编过程改动了源文件。")
        require(f"已生成汇编手册：{output}" in result.stdout, "终端没有报告生成结果。")
        print("通过：章节顺序、目录锚点、正文和源文件均符合预期。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, UnicodeError, ValueError, IndexError) as error:
        raise SystemExit(f"Markdown 汇编冒烟验证失败：{error}") from error
