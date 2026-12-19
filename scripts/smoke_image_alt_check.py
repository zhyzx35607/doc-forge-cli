#!/usr/bin/env python3
"""Exercise the installed doc-forge image-alt checker end to end."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path


SOURCE_WITH_MISSING_ALT = """# 图片替代文本检查

![已有替代文本](images/with-alt.svg)

![](images/missing-alt.svg)

![](images/titled.svg "图片标题不能替代替代文本")
"""
SOURCE_WITH_ALT = """# 图片替代文本检查

![已有替代文本](images/with-alt.svg)

![补充的替代文本](images/missing-alt.svg)

![补充的替代文本](images/titled.svg "图片标题")
"""
SUCCESS_SUMMARY = "未发现缺少替代文本的图片。"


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


def _run_check(executable: str, source: Path) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [executable, "image-alt-check", str(source)],
        cwd=source.parent,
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


def main() -> int:
    executable = _find_cli()
    temporary_path: Path | None = None

    with tempfile.TemporaryDirectory(prefix="doc-forge-image-alt-check-") as temporary:
        temporary_path = Path(temporary)
        source = temporary_path / "guide.md"
        source.write_text(SOURCE_WITH_MISSING_ALT, encoding="utf-8")

        missing = _run_check(executable, source)
        if missing.returncode == 0:
            raise RuntimeError("包含缺少替代文本图片的检查应返回非零退出码")
        expected_diagnostics = (
            "guide.md:5  images/missing-alt.svg",
            "guide.md:7  images/titled.svg",
        )
        output = missing.stdout + missing.stderr
        for expected in expected_diagnostics:
            if expected not in output:
                raise RuntimeError(f"缺少图片替代文本报告未包含 {expected!r}：\n{output}")
        print("PASS 缺少替代文本报告包含文件路径、行号和图片地址，且返回非零退出码")

        source.write_text(SOURCE_WITH_ALT, encoding="utf-8")
        repaired = _run_check(executable, source)
        if repaired.returncode != 0:
            raise RuntimeError(f"修复后的检查应返回 0，实际为 {repaired.returncode}")
        if repaired.stdout.strip() != SUCCESS_SUMMARY:
            raise RuntimeError(
                f"成功检查没有输出预期提示 {SUCCESS_SUMMARY!r}：\n"
                f"{repaired.stdout}{repaired.stderr}"
            )
        print("PASS 修复后的检查输出成功提示并返回退出码 0")

    if temporary_path is not None and temporary_path.exists():
        raise RuntimeError(f"临时目录未清理：{temporary_path}")
    print("图片替代文本检查端到端冒烟验证通过，临时文件已清理。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
