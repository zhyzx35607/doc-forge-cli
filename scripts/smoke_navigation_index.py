#!/usr/bin/env python3
"""Exercise the nav-index CLI with a temporary Markdown directory."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def run_cli(source: Path, output: Path) -> None:
    command = [
        sys.executable,
        "-m",
        "doc_forge.cli",
        "nav-index",
        str(source),
        "--out",
        str(output),
        "--title",
        "示例导航",
    ]
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    if result.returncode:
        raise RuntimeError(f"nav-index CLI exited with code {result.returncode}")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def check_index(output: Path, source_files: dict[str, Path], old_title: str | None) -> str:
    text = output.read_text(encoding="utf-8")
    require(
        text.count("<!-- doc-forge:navigation-index -->") == 1,
        "输出缺少唯一的导航索引生成标记",
    )
    require("\n# 示例导航\n" in text, "输出缺少指定的导航标题")

    lines = text.splitlines()
    guide_line = next((line for line in lines if "**指南**" in line), None)
    nested_line = next((line for line in lines if "**维护**" in line), None)
    require(guide_line is not None and nested_line is not None, "输出缺少目录层级")
    guide_indent = len(guide_line) - len(guide_line.lstrip())
    nested_indent = len(nested_line) - len(nested_line.lstrip())
    require(nested_indent > guide_indent, "嵌套目录没有缩进到下一层")

    links = dict(LINK_RE.findall(text))
    for label, target in source_files.items():
        require(label in links, f"索引缺少文档标题 {label!r}")
        url = urlsplit(links[label])
        require(
            not url.scheme and not url.netloc and not url.path.startswith("/"),
            f"链接不是相对路径：{links[label]}",
        )
        resolved = (output.parent / unquote(url.path)).resolve()
        require(resolved == target.resolve(), f"链接没有指向 {target}: {links[label]}")
    if old_title is not None:
        require(old_title not in text, f"更新后的索引仍包含旧标题 {old_title!r}")
    return text


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="doc-forge-nav-index-") as temporary:
        work = Path(temporary)
        source = work / "文档"
        generated = work / "构建"
        source.mkdir()
        generated.mkdir()

        start = source / "开始.md"
        setup = source / "指南" / "安装 指南.md"
        backup = source / "指南" / "维护" / "备份.md"
        setup.parent.mkdir(parents=True)
        backup.parent.mkdir(parents=True)
        start.write_text("# 快速开始\n", encoding="utf-8")
        setup.write_text("# 安装说明\n", encoding="utf-8")
        backup.write_text("# 恢复数据\n", encoding="utf-8")
        output = generated / "导航.md"

        run_cli(source, output)
        first = check_index(
            output,
            {"快速开始": start, "安装说明": setup, "恢复数据": backup},
            None,
        )
        require("%20" in first, "链接中的空格没有 URL 编码")
        print("PASS 标题、两层目录和指向源文档的相对链接")

        start.write_text("# 开始阅读\n", encoding="utf-8")
        backup.unlink()
        run_cli(source, output)
        second = output.read_text(encoding="utf-8")
        require(second != first, "第二次运行没有更新生成的索引")
        require("开始阅读" in second, "第二次运行没有更新文档标题")
        require("快速开始" not in second, "第二次运行仍包含旧文档标题")
        require("恢复数据" not in second, "第二次运行仍包含已删除文档")
        require("**维护**" not in second, "第二次运行仍包含已删除文档所在目录")
        print("PASS 重复运行更新了索引并移除了过期条目")

    print("导航索引端到端冒烟验证通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
