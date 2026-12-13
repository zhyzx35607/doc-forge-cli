#!/usr/bin/env python3
"""Exercise snippet syncing through the installed doc-forge executable."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path


MARKER = '<!-- doc-forge:snippet path="../源代码/示例.py" -->'
FENCE = "````"
SOURCE = '''from pathlib import Path

value = Path("数据/输入.txt").read_text(encoding="utf-8").strip()
print(f"同步成功：{value}")
print("连续反引号：```")
'''
STALE = 'print("旧版本")\n'
BODY_BEFORE = """# 示例指南

同步正文在预览和写入时都应保留。

"""
BODY_AFTER = """

## 其他示例

```text
此无关代码块必须逐字保留。
```

末尾正文保持不变。
"""


def _run_cli(executable: str, document: Path, *options: str) -> subprocess.CompletedProcess[str]:
    command = [executable, "sync-snippets", str(document), *options]
    result = subprocess.run(
        command,
        cwd=document.parent.parent,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    return result


def _python_block(markdown: str) -> str:
    lines = markdown.splitlines(keepends=True)
    marker_index = next(
        (index for index, line in enumerate(lines) if line.rstrip("\r\n") == MARKER),
        None,
    )
    if marker_index is None or marker_index + 1 >= len(lines):
        raise RuntimeError("文档中找不到同步标记或其后的代码围栏。")

    opening = lines[marker_index + 1].rstrip("\r\n")
    opening_match = re.fullmatch(r" {0,3}(`{3,})python", opening)
    if opening_match is None:
        raise RuntimeError("同步标记后应为 Python fenced code block。")
    fence = opening_match.group(1)

    for index in range(marker_index + 2, len(lines)):
        closing = lines[index].rstrip("\r\n")
        closing_match = re.fullmatch(r" {0,3}(`+)[ \t]*", closing)
        if closing_match and len(closing_match.group(1)) >= len(fence):
            return "".join(lines[marker_index + 2 : index])
    raise RuntimeError("同步 Python 代码块缺少闭合围栏。")


def _run_python(command: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


def _find_cli() -> str:
    executable = shutil.which("doc-forge")
    if executable is not None:
        return executable

    executable_name = "doc-forge.exe" if sys.platform == "win32" else "doc-forge"
    bin_directory = "Scripts" if sys.platform == "win32" else "bin"
    candidates = [Path(sysconfig.get_path("scripts")) / executable_name]
    project_root = Path(__file__).resolve().parents[1]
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


def main() -> int:
    executable = _find_cli()

    with tempfile.TemporaryDirectory(prefix="doc-forge-sync-snippets-") as temporary:
        work = Path(temporary)
        source = work / "源代码" / "示例.py"
        input_file = work / "数据" / "输入.txt"
        document = work / "文档" / "示例指南.md"
        source.parent.mkdir(parents=True)
        input_file.parent.mkdir(parents=True)
        document.parent.mkdir(parents=True)
        source.write_text(SOURCE, encoding="utf-8")
        input_file.write_text("本地样本\n", encoding="utf-8")

        original = (
            BODY_BEFORE
            + MARKER
            + f"\n{FENCE}python\n"
            + STALE
            + FENCE
            + BODY_AFTER
        )
        document.write_text(original, encoding="utf-8")

        stale_check = _run_cli(executable, document, "--check")
        if stale_check.returncode == 0:
            raise RuntimeError("过期代码块的 --check 应返回非零退出码。")
        if document.read_text(encoding="utf-8") != original:
            raise RuntimeError("--check 改写了 Markdown 文档。")
        print("PASS 过期 --check 返回非零且文档不变")

        preview = _run_cli(executable, document)
        if preview.returncode != 0:
            raise RuntimeError(f"默认预览失败，退出码 {preview.returncode}。")
        if document.read_text(encoding="utf-8") != original:
            raise RuntimeError("默认预览改写了 Markdown 文档。")
        if "同步成功" not in preview.stdout:
            raise RuntimeError("默认预览未展示待同步的源代码。")
        print("PASS 默认预览展示变更且文档不变")

        write = _run_cli(executable, document, "--write")
        if write.returncode != 0:
            raise RuntimeError(f"--write 失败，退出码 {write.returncode}。")
        synced = document.read_text(encoding="utf-8")
        if synced == original:
            raise RuntimeError("--write 没有更新过期代码块。")
        if not synced.startswith(BODY_BEFORE + MARKER + f"\n{FENCE}python\n"):
            raise RuntimeError("同步时改动了代码块之前的无关正文或标记。")
        if not synced.endswith(FENCE + BODY_AFTER):
            raise RuntimeError("同步时改动了无关代码块或代码块之后的正文。")
        block = _python_block(synced)
        if block != SOURCE:
            raise RuntimeError("同步后的 Python 代码块与源文件内容不一致。")
        print("PASS --write 同步源代码并保留无关正文和代码块")

        before_check = document.read_bytes()
        clean_check = _run_cli(executable, document, "--check")
        if clean_check.returncode != 0:
            raise RuntimeError(f"同步后的 --check 应成功：{clean_check.stdout}{clean_check.stderr}")
        if document.read_bytes() != before_check:
            raise RuntimeError("成功的 --check 改写了 Markdown 文档。")
        print("PASS 同步后的 --check 返回零")

        source_result = _run_python([sys.executable, str(source)], cwd=work)
        extracted_result = _run_python([sys.executable, "-c", block], cwd=work)
        if source_result.returncode or extracted_result.returncode:
            raise RuntimeError(
                "源文件或提取出的代码块运行失败：\n"
                f"source: {source_result.stderr}\nextracted: {extracted_result.stderr}"
            )
        if (source_result.stdout, source_result.stderr) != (
            extracted_result.stdout,
            extracted_result.stderr,
        ):
            raise RuntimeError("源文件与同步后的 Python 代码块输出不一致。")
        print(f"PASS 源文件与提取代码运行输出一致：{source_result.stdout.strip()}")

    print("代码片段同步端到端冒烟验证通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
