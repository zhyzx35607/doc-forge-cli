#!/usr/bin/env python3
"""通过已安装的 CLI 验证多份 Markdown 合并为离线 HTML。"""

from __future__ import annotations

import base64
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

TITLE = "值班运行手册"
FIRST_BODY = "接班时先确认监控采集仍在运行。"
SECOND_BODY = "恢复后记录告警关闭时间。"
STATUS_IMAGE = (
    "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAYAAADED76LAAAAKklEQVR4nGNgQAK6LUH/QZgBG4BJYlWELomiCJck"
    "XBFBBQStIMqR+LwJAD9fUFFV28bZAAAAAElFTkSuQmCC"
)
NAVIGATION = re.compile(r"<nav\b[^>]*>(.*?)</nav>", re.DOTALL)


def _run_cli(
    executable: Path,
    work: Path,
    *arguments: str,
    expected_status: int = 0,
    diagnostic: str | None = None,
) -> None:
    command = [str(executable), *arguments]
    print(f"$ {shlex.join(command)}", flush=True)
    result = subprocess.run(
        command,
        cwd=work,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if result.stdout:
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    if result.stderr:
        print(result.stderr, end="" if result.stderr.endswith("\n") else "\n", file=sys.stderr)
    print(f"命令退出码为 {result.returncode}", flush=True)
    if result.returncode != expected_status:
        raise RuntimeError(f"命令退出码应为 {expected_status}，实际为 {result.returncode}")
    if diagnostic is not None and diagnostic not in result.stderr:
        raise RuntimeError(f"命令错误消息缺少“{diagnostic}”")


def _check_page(page: str) -> None:
    if f"<title>{TITLE}</title>" not in page:
        raise RuntimeError("HTML 页面标题应来自第一个输入的一级标题")
    first_position = page.find(f"<p>{FIRST_BODY}</p>")
    second_position = page.find(f"<p>{SECOND_BODY}</p>")
    if not 0 <= first_position < second_position:
        raise RuntimeError("HTML 正文应按命令行输入顺序包含两份文档")

    navigation = NAVIGATION.search(page)
    if navigation is None:
        raise RuntimeError("HTML 页面缺少默认目录")
    heading_ids = re.findall(r'<h[1-6]\b[^>]*\sid="([^"]+)"', page)
    if len(heading_ids) != 4 or len(set(heading_ids)) != len(heading_ids):
        raise RuntimeError("合并后的四个标题应各有唯一的锚点")
    targets = re.findall(r'href="#([^"]+)"', navigation[1])
    if [unquote(target) for target in targets] != heading_ids:
        raise RuntimeError("目录链接应依次指向合并页面中的每个标题")

    code = re.search(r'<pre class="codehilite">(.*?)</pre>', page, re.DOTALL)
    if code is None or '<span class="k">def</span>' not in code[1]:
        raise RuntimeError("Python 代码块缺少关键字高亮")
    styles = re.search(r"<style>(.*?)</style>", page, re.DOTALL)
    if styles is None or re.search(r"\.codehilite\s+\.k\s*\{", styles[1]) is None:
        raise RuntimeError("HTML 页面缺少关键字高亮的内联样式")

    image = re.search(r'<img\b[^>]*\ssrc="([^"]+)"', page)
    if image is None or image[1] != f"data:image/png;base64,{STATUS_IMAGE}":
        raise RuntimeError("HTML 页面应内嵌第二份文档引用的本地图片")


def main() -> int:
    executable = shutil.which("doc-forge", path=str(Path(sys.executable).parent))
    executable = executable or shutil.which("doc-forge")
    if executable is None:
        raise RuntimeError("找不到已安装的 doc-forge 命令，请先安装项目")
    cli = Path(executable).absolute()

    with tempfile.TemporaryDirectory(prefix="doc-forge-html-export-") as temporary:
        work = Path(temporary)
        first = work / "02-值班" / "02-值班手册.md"
        second = work / "01-恢复" / "01-故障恢复.md"
        image = second.with_name("状态灯.png")
        blank = work / "blank.md"
        first.parent.mkdir()
        second.parent.mkdir()
        first.write_text(
            f"# {TITLE}\n\n"
            f"## 检查清单\n\n{FIRST_BODY}\n\n"
            "```python\ndef is_healthy(status_code):\n    return status_code == 200\n```\n",
            encoding="utf-8",
        )
        second.write_text(
            f"# 故障恢复手册\n\n## 检查清单\n\n{SECOND_BODY}\n\n"
            f"![服务状态]({image.name})\n",
            encoding="utf-8",
        )
        image.write_bytes(base64.b64decode(STATUS_IMAGE))
        blank.write_text(" \n\t\n", encoding="utf-8")
        sources = {path: path.read_bytes() for path in (first, second, image, blank)}

        first_arg = str(first.relative_to(work))
        second_arg = str(second.relative_to(work))
        output = work / "merged.html"
        _run_cli(cli, work, "html", first_arg, second_arg, "--output", output.name)
        _check_page(output.read_text(encoding="utf-8"))

        no_toc = work / "no-toc.html"
        _run_cli(cli, work, "html", first_arg, second_arg, "--output", no_toc.name, "--no-toc")
        page = no_toc.read_text(encoding="utf-8")
        if NAVIGATION.search(page) or any(body not in page for body in (FIRST_BODY, SECOND_BODY)):
            raise RuntimeError("--no-toc 应保留合并正文并省略目录")

        _run_cli(
            cli, work, "html", first_arg, "missing.md", "--output", "invalid.html",
            expected_status=2, diagnostic="不存在",
        )
        _run_cli(
            cli, work, "html", first_arg, blank.name, "--output", "invalid.html",
            expected_status=2, diagnostic="不能为空",
        )
        _run_cli(
            cli, work, "html", "--output", "invalid.html",
            expected_status=2, diagnostic="缺少必填参数",
        )

        for path, original in sources.items():
            if path.read_bytes() != original:
                raise RuntimeError(f"导出修改了输入文件 {path.relative_to(work)}")
        actual_files = {path for path in work.rglob("*") if path.is_file()}
        if actual_files != {*sources, output, no_toc}:
            raise RuntimeError("导出应仅生成两份预期 HTML 文件")

        print("Markdown HTML 导出冒烟检查通过。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Markdown HTML 导出烟测失败：{error}", file=sys.stderr)
        raise SystemExit(1) from error
