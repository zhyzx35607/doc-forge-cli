#!/usr/bin/env python3
"""Exercise the Doc Forge local link checker and site builder."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir


REPOSITORY = Path(__file__).resolve().parents[1]
ENCODED_DUPLICATE_ANCHOR = "%e9%87%8D%E5%A4%8d%E6%A0%87%E9%A2%98-1"
ENCODED_MISSING_ANCHOR = "%e4%B8%8d%E5%AD%98%E5%9C%A8%E7%9A%84%E7%AB%A0%E8%8A%82"

GUIDE = """# 安装指南

[补充材料](补充材料.md)

## 重复标题

第一处重复标题。

## 重复标题

第二处重复标题。
"""

INDEX = f"""# 文档链接检查

[有效文件](<指南/安装 指南.md>)
[有效中文章节](指南/安装%20指南.md#重复标题)
[重复标题锚点](指南/安装%20指南.md#{ENCODED_DUPLICATE_ANCHOR})
[当前文档标题](#文档链接检查)
[外部链接](https://example.invalid/guide)
"""


def _find_cli() -> list[str]:
    executable = shutil.which("doc-forge")
    if executable:
        return [str(Path(executable).absolute())]
    raise RuntimeError("未找到已安装的 doc-forge 命令，请先运行 python -m pip install .")


def _snapshot(documents: Path) -> dict[Path, bytes]:
    return {
        path.relative_to(documents): path.read_bytes()
        for path in documents.rglob("*")
        if path.is_file()
    }


def _run(command: list[str], documents: Path, expected_code: int) -> list[str]:
    before = _snapshot(documents)
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    print(f"$ {shlex.join(command)}", flush=True)
    result = subprocess.run(
        command, cwd=documents.parent, env=environment, capture_output=True, encoding="utf-8", check=False
    )
    for stream, output in (("stdout", result.stdout), ("stderr", result.stderr)):
        print(f"{stream}:\n{output or '（空）'}", end="" if output.endswith("\n") else "\n")
    print(f"退出状态：{result.returncode}", flush=True)
    if result.returncode != expected_code:
        raise RuntimeError(f"预期退出码为 {expected_code}，实际为 {result.returncode}")
    if result.stderr:
        raise RuntimeError("命令产生了预期之外的 stderr 输出")
    if _snapshot(documents) != before:
        raise RuntimeError("命令修改了源文档目录中的文件")
    return result.stdout.splitlines()


def _check(cli: list[str], documents: Path, source: Path, *issues: str) -> None:
    summary = (
        f"链接检查完成，发现 {len(issues)} 个失效链接。"
        if issues
        else "链接检查完成，未发现失效链接。"
    )
    expected = [summary, *issues, "外部 URL 未检查。"]
    actual = _run([*cli, "check-links", str(source)], documents, 1 if issues else 0)
    if actual != expected:
        raise RuntimeError(f"链接检查输出与预期不同。预期各行：{expected!r}")


class _HeadingIds(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            heading_id = dict(attrs).get("id")
            if heading_id is not None:
                self.ids.append(heading_id)


def _check_heading_ids(page: Path, expected: list[str]) -> None:
    parser = _HeadingIds()
    parser.feed(page.read_text(encoding="utf-8"))
    parser.close()
    if parser.ids != expected:
        raise RuntimeError(f"{page.name} 的标题 ID 为 {parser.ids!r}，预期为 {expected!r}")
    print(f"{page.name} 的标题 ID：{', '.join(parser.ids)}")


def main() -> int:
    cli = _find_cli()

    temporary_root = Path(os.environ.get("TMPDIR") or gettempdir()).resolve()
    if temporary_root.is_relative_to(REPOSITORY):
        raise RuntimeError("请将临时目录设置在源码仓库外")
    temporary_root.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(prefix="doc-forge-local-link-check-", dir=temporary_root) as temporary:
        workspace = Path(temporary).resolve()
        if workspace.is_relative_to(REPOSITORY):
            raise RuntimeError("请将临时目录设置在源码仓库外")
        print(f"CLI 运行目录：{workspace}", flush=True)

        documents = workspace / "docs"
        index = documents / "index.md"
        guide = documents / "指南" / "安装 指南.md"
        supplement = guide.with_name("补充材料.md")
        guide.parent.mkdir(parents=True)
        index.write_text(INDEX, encoding="utf-8")
        guide.write_text(GUIDE, encoding="utf-8")
        supplement.write_text("# 补充材料\n", encoding="utf-8")

        _check(cli, documents, documents)

        supplement.unlink()
        _check(
            cli,
            documents,
            documents,
            "指南/安装 指南.md:3  补充材料 → 补充材料.md  目标文件不存在",
        )
        supplement.write_text("# 补充材料\n", encoding="utf-8")
        _check(cli, documents, documents)

        index.write_text(
            INDEX.replace(ENCODED_DUPLICATE_ANCHOR, ENCODED_MISSING_ANCHOR),
            encoding="utf-8",
        )
        _check(
            cli,
            documents,
            index,
            "index.md:5  重复标题锚点 → 指南/安装 指南.md#不存在的章节"
            f"（原始链接：指南/安装%20指南.md#{ENCODED_MISSING_ANCHOR}）  标题锚点不存在",
        )

        index.write_text(INDEX, encoding="utf-8")
        _check(cli, documents, documents)

        site = workspace / "site"
        _run([*cli, "site", "build", str(documents), "--out", str(site)], documents, 0)
        _check_heading_ids(site / "index.html", ["文档链接检查"])
        _check_heading_ids(site / "指南" / "安装 指南.html", ["安装指南", "重复标题", "重复标题-1"])

    if workspace.exists():
        raise RuntimeError(f"临时目录未清理：{workspace}")
    print("本地链接检查冒烟验证通过，临时文件已清理。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
