#!/usr/bin/env python3
"""Exercise in-place Markdown TOC generation and link validation."""

from __future__ import annotations

import difflib
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
TOC_START = "<!-- doc-forge:toc:start -->"
TOC_END = "<!-- doc-forge:toc:end -->"
PREFIX_TEXT = "这是目录外的开头正文，目录不应吞掉这段内容。"
SUFFIX_TEXT = "这是目录外的结尾正文。"
FENCED_HEADINGS = """```markdown
# 代码块中的伪标题
## 安装步骤
[代码块中的伪链接](#不存在的代码标题)
```"""
OLD_TOC = """## 旧目录伪标题

[旧目录中的伪链接](#不存在的旧目录标题)"""
FIXTURE = f"""# 产品交付指南

{PREFIX_TEXT}

{TOC_START}

{OLD_TOC}

{TOC_END}

## 安装：准备环境

## 安装步骤

### 准备环境

## 安装步骤

### 验收清单

{FENCED_HEADINGS}

## 发布说明

### 交付包

{SUFFIX_TEXT}
"""


def _find_cli() -> str:
    executable = shutil.which("doc-forge")
    if executable is None:
        raise RuntimeError(
            "找不到 doc-forge 可执行文件；请先安装 doc-forge，并确保其位于 PATH。"
        )
    return executable


def _print_output(label: str, output: str) -> None:
    print(f"{label}：")
    if output:
        print(output, end="" if output.endswith("\n") else "\n")
    else:
        print("(空)")


def _run_cli(
    executable: str,
    *arguments: str,
    cwd: Path,
    expected: int = 0,
) -> subprocess.CompletedProcess[str]:
    command = [executable, *arguments]
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except OSError as error:
        raise RuntimeError(f"无法执行命令 {shlex.join(command)}：{error}") from error

    print(f"命令：{shlex.join(command)}")
    print(f"工作目录：{cwd}")
    _print_output("标准输出", result.stdout)
    _print_output("标准错误", result.stderr)
    print(f"退出码：{result.returncode}")
    if result.returncode != expected:
        raise RuntimeError(
            f"命令 {shlex.join(command)} 应返回退出码 {expected}，"
            f"实际为 {result.returncode}。"
        )
    return result


def _unified_diff(before: bytes, after: bytes, path: Path) -> str:
    try:
        before_lines = before.decode("utf-8").splitlines(keepends=True)
        after_lines = after.decode("utf-8").splitlines(keepends=True)
    except UnicodeDecodeError as error:
        raise RuntimeError(f"无法将 {path} 按 UTF-8 解码以生成差异：{error}") from error

    diff = difflib.unified_diff(
        before_lines,
        after_lines,
        fromfile=f"{path}（写回前）",
        tofile=f"{path}（写回后）",
    )
    rendered = "".join(diff)
    return rendered if rendered else "(无差异)"


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _managed_toc(markdown: str) -> str:
    start = markdown.find(TOC_START)
    end = markdown.find(TOC_END)
    _require(start != -1 and end != -1 and start < end, "找不到完整且顺序正确的托管目录标记")
    return markdown[start : end + len(TOC_END)]


def _outside_managed_toc(markdown: str) -> tuple[str, str]:
    start = markdown.index(TOC_START)
    end = markdown.index(TOC_END, start) + len(TOC_END)
    return markdown[:start], markdown[end:]


def main() -> int:
    executable = _find_cli()

    with tempfile.TemporaryDirectory(prefix="doc-forge-toc-sync-") as temporary:
        work = Path(temporary)
        markdown_path = work / "嵌套" / "交付文档" / "产品交付指南.md"
        markdown_path.parent.mkdir(parents=True)
        original = FIXTURE.replace("\n", "\r\n")
        markdown_path.write_bytes(original.encode("utf-8"))

        toc_command = ("toc", str(markdown_path), "--in-place")
        before_first = markdown_path.read_bytes()
        _run_cli(executable, *toc_command, cwd=ROOT)
        after_first = markdown_path.read_bytes()
        print("首次写回差异：")
        print(_unified_diff(before_first, after_first, markdown_path))

        _run_cli(executable, *toc_command, cwd=ROOT)
        after_second = markdown_path.read_bytes()
        print("第二次写回差异：")
        print(_unified_diff(after_first, after_second, markdown_path))
        _require(
            after_second == after_first,
            "第二次 --in-place 运行改变了文档字节内容，目录同步不是幂等的。",
        )

        updated = after_first.decode("utf-8")
        original_outside = _outside_managed_toc(original)
        updated_outside = _outside_managed_toc(updated)
        _require(
            updated_outside == original_outside,
            "目录标记区域外的正文或换行内容被改写。",
        )
        _require(
            after_first.count(b"\n") == after_first.count(b"\r\n"),
            "写回后文档不再保持 CRLF 换行风格。",
        )

        toc = _managed_toc(updated)
        expected_toc_lines = (
            "- [产品交付指南](#产品交付指南)",
            "  - [安装：准备环境](#安装准备环境)",
            "  - [安装步骤](#安装步骤)",
            "    - [准备环境](#准备环境)",
            "  - [安装步骤](#安装步骤-1)",
            "    - [验收清单](#验收清单)",
            "  - [发布说明](#发布说明)",
            "    - [交付包](#交付包)",
        )
        for line in expected_toc_lines:
            _require(line in toc, f"托管目录缺少预期行：{line}")
        for excluded_text in (
            "代码块中的伪标题",
            "旧目录伪标题",
            "旧目录中的伪链接",
            "不存在的代码标题",
            "不存在的旧目录标题",
        ):
            _require(excluded_text not in toc, f"排除内容错误地进入托管目录：{excluded_text}")

        for title in (
            "产品交付指南",
            "安装：准备环境",
            "安装步骤",
            "准备环境",
            "验收清单",
            "发布说明",
            "交付包",
        ):
            _require(title in updated, f"写回后的文档缺少中文标题：{title}")

        _require(updated.count(TOC_START) == 1, "写回后的文档包含多个目录开始标记")
        _require(updated.count(TOC_END) == 1, "写回后的文档包含多个目录结束标记")
        _require(updated.count(PREFIX_TEXT) == 1, "目录外的开头正文没有保持原样")
        _require(updated.count(SUFFIX_TEXT) == 1, "目录外的结尾正文没有保持原样")
        _require(
            FENCED_HEADINGS in updated.replace("\r\n", "\n"),
            "代码块中的伪标题正文被改写或删除",
        )

        _run_cli(executable, "link-audit", str(markdown_path), cwd=ROOT)

        unmarked_path = work / "没有目录标记.md"
        unmarked = "# 未标记文档\r\n\r\n## 中文标题\r\n\r\n正文保持原样。\r\n"
        unmarked_bytes = unmarked.encode("utf-8")
        unmarked_path.write_bytes(unmarked_bytes)
        missing_marker_result = _run_cli(
            executable,
            "toc",
            str(unmarked_path),
            "--in-place",
            cwd=ROOT,
            expected=2,
        )
        _require(
            "未找到成对的 Doc Forge 目录标记" in missing_marker_result.stderr,
            "无标记写回失败时没有给出中文标记提示。",
        )
        _require(
            unmarked_path.read_bytes() == unmarked_bytes,
            "没有目录标记时，--in-place 改动了原文件。",
        )

    print("TOC 同步冒烟验证通过，目录写回幂等且链接审计成功。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"TOC 同步冒烟验证失败：{error}", file=sys.stderr)
        raise SystemExit(1) from error
