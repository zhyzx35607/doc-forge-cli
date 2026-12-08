#!/usr/bin/env python3
"""在临时目录创建带版本标签和中文提交的发布说明示例仓库。"""

from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRATCH = ROOT / ".tmp"


def run(command: list[str], *, cwd: Path | None = None) -> str:
    result = subprocess.run(command, cwd=cwd, text=True, capture_output=True, check=False)
    if result.returncode:
        raise RuntimeError(f"命令执行失败：{' '.join(command)}\n{result.stderr}")
    return result.stdout


def git(repository: Path, *arguments: str) -> str:
    return run(["git", "-C", str(repository), *arguments])


def _commit(repository: Path, message: str, relative_path: str, content: str) -> None:
    file_path = repository / relative_path
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(content.rstrip() + "\n", encoding="utf-8")
    git(repository, "add", relative_path)
    git(repository, "commit", "-m", message)


def create_demo_repository(directory: Path) -> tuple[Path, Path]:
    """创建示例 Git 仓库，返回仓库根目录和手册目录。"""
    repository = directory.resolve()
    if repository.exists() and any(repository.iterdir()):
        raise ValueError(f"目标目录必须为空：{repository}")
    repository.mkdir(parents=True, exist_ok=True)
    handbook = repository / "handbook"
    handbook.mkdir()

    git(repository, "init", "-b", "main")
    git(repository, "config", "user.name", "Doc Forge 示例")
    git(repository, "config", "user.email", "doc-forge-demo")
    (handbook / "index.md").write_text("# 示例手册\n\n这是用于演示发布说明生成的手册。\n", encoding="utf-8")
    (handbook / "doc-forge.toml").write_text(
        'title = "示例手册"\n'
        'nav_order = ["index.md", "releases/v2.0.0.md"]\n\n'
        '[release_notes]\n'
        'repository_url = "https://github.com/example/doc-forge-demo"\n'
        'issue_url = "https://github.com/example/doc-forge-demo/issues/{number}"\n\n'
        '[[release_notes.groups]]\n'
        'title = "新增"\n'
        'patterns = ["^功能："]\n\n'
        '[[release_notes.groups]]\n'
        'title = "修复"\n'
        'patterns = ["^修复："]\n\n'
        '[[release_notes.groups]]\n'
        'title = "重大变更"\n'
        'patterns = ["^重大变更："]\n',
        encoding="utf-8",
    )
    git(repository, "add", "handbook/index.md", "handbook/doc-forge.toml")
    git(repository, "commit", "-m", "文档：创建示例手册")
    git(repository, "tag", "v1.0.0")

    _commit(
        repository,
        "功能：新增中文全文检索\n\n关联议题：#101",
        "handbook/search.md",
        "# 中文全文检索\n\n现在可以按短语查找手册内容。",
    )
    _commit(
        repository,
        "修复：空关键词不再导致崩溃\n\n关联议题：#102",
        "handbook/empty-search.md",
        "# 空关键词处理\n\n空关键词会显示提示，而不会导致页面崩溃。",
    )
    _commit(
        repository,
        "重大变更：更新搜索索引格式\n\n关联议题：#103",
        "handbook/index-format.md",
        "# 搜索索引格式\n\n新版索引改用紧凑结构。",
    )
    _commit(
        repository,
        "优化：缩短首页首次加载时间",
        "handbook/performance.md",
        "# 页面性能\n\n首次打开首页所需时间更短。",
    )
    _commit(
        repository,
        "文档：补充离线使用指南",
        "handbook/offline.md",
        "# 离线使用\n\n说明如何在本地打开构建后的手册。",
    )
    git(repository, "tag", "v2.0.0")
    git(repository, "remote", "add", "origin", "https://github.com/example/doc-forge-demo.git")
    return repository, handbook


def main() -> int:
    parser = argparse.ArgumentParser(description="创建带两个版本标签和中文提交的 Git 示例仓库。")
    parser.add_argument(
        "--directory",
        type=Path,
        help="示例仓库的目标目录；省略时创建在系统临时目录并保留",
    )
    args = parser.parse_args()

    SCRATCH.mkdir(parents=True, exist_ok=True)
    directory = args.directory or Path(
        tempfile.mkdtemp(prefix="doc-forge-release-demo-", dir=SCRATCH)
    )
    repository, handbook = create_demo_repository(directory)
    print(f"已创建示例仓库：{repository}")
    print(f"手册目录：{handbook}")
    print("生成发布说明示例：")
    print(
        f"  doc-forge release-notes --from v1.0.0 --to v2.0.0 "
        f"--source {handbook} --output {handbook / 'releases' / 'v2.0.0.md'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
