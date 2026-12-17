#!/usr/bin/env python3
"""通过真实 CLI 冒烟验证 Markdown 文档差异报告。"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPORT_MESSAGE = "已导出 Markdown 差异报告"


def run_cli(old: Path, new: Path, report: Path) -> str:
    command = [
        sys.executable,
        "-m",
        "doc_forge.cli",
        "document-diff",
        str(old),
        str(new),
        "--out",
        str(report),
    ]
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    output = result.stdout + result.stderr
    if result.returncode != 0:
        raise RuntimeError(
            f"命令退出码为 {result.returncode}：{' '.join(command)}\n{output}"
        )
    print(output, end="")
    return output


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="doc-forge-document-diff-") as directory:
        work = Path(directory)
        old = work / "旧版.md"
        new = work / "新版.md"
        report = work / "差异报告.md"
        old.write_text(
            "# 文档标题\n\n保留的内容。\n\n需要修改的旧段落。\n\n稳定锚点一。\n\n待删除的内容。\n\n稳定锚点二。\n",
            encoding="utf-8",
        )
        new.write_text(
            "# 文档标题\n\n保留的内容。\n\n修改后的新段落。\n\n稳定锚点一。\n\n稳定锚点二。\n\n新增的内容。\n",
            encoding="utf-8",
        )

        terminal = run_cli(old, new, report)
        for expected in (
            "修改",
            "新增",
            "删除",
            "旧文来源",
            "新文来源",
            old.name,
            new.name,
            EXPORT_MESSAGE,
        ):
            require(expected in terminal, f"终端输出缺少预期内容：{expected}")
        require(report.is_file(), "CLI 未生成 Markdown 差异报告")
        markdown = report.read_text(encoding="utf-8")
        for expected in ("修改", "新增", "删除", old.name, new.name):
            require(expected in markdown, f"Markdown 报告缺少预期内容：{expected}")

        identical_report = work / "相同内容报告.md"
        identical_terminal = run_cli(old, old, identical_report)
        require("内容相同" in identical_terminal, "相同文件比较未提示内容相同")
        require(EXPORT_MESSAGE in identical_terminal, "相同文件比较未提示报告导出成功")
        require(identical_report.is_file(), "相同文件比较未生成 Markdown 报告")

    print("Markdown 文档差异真实 CLI 冒烟验证通过。")


if __name__ == "__main__":
    main()
