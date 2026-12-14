from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from doc_forge import cli


def test_toc_parser_accepts_file_and_directory_modes(tmp_path: Path) -> None:
    parser = cli.make_parser()

    file_args = parser.parse_args(["toc", str(tmp_path / "guide.md")])
    directory_args = parser.parse_args(
        ["toc", "--input-dir", str(tmp_path / "docs"), "--output", str(tmp_path / "nav.md")]
    )

    assert file_args.source == tmp_path / "guide.md"
    assert file_args.input_dir is None
    assert directory_args.source is None
    assert directory_args.input_dir == tmp_path / "docs"
    assert directory_args.out == tmp_path / "nav.md"


def test_toc_directory_mode_runs_as_module_and_reports_warnings(tmp_path: Path) -> None:
    source = tmp_path / "文档"
    source.mkdir()
    (source / "开始.md").write_text("# 开始\n\n## 安装\n", encoding="utf-8")
    (source / "补充.md").write_text("没有一级标题。\n", encoding="utf-8")
    output = tmp_path / "生成" / "导航.md"

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge",
            "toc",
            "--input-dir",
            str(source),
            "--output",
            str(output),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert f"已生成 Markdown 导航页：{output}" in result.stdout
    assert "警告：补充.md:1: 未找到一级标题，已使用文件名作为页面标题" in result.stdout
    navigation = output.read_text(encoding="utf-8")
    assert "# 文档" in navigation
    assert "[开始](../%E6%96%87%E6%A1%A3/%E5%BC%80%E5%A7%8B.md)" in navigation
    assert "[补充](../%E6%96%87%E6%A1%A3/%E8%A1%A5%E5%85%85.md)" in navigation
