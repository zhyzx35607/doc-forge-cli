#!/usr/bin/env python3
"""Exercise directory-wide TOC generation through the Doc Forge CLI."""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
LINK_RE = re.compile(
    r"^(?P<indent> *)[-*+] \[(?P<label>(?:\\.|[^\]])*)\]\((?P<href>[^)]*)\)\s*$"
)


def _run_cli(source: Path, output: Path) -> subprocess.CompletedProcess[str]:
    command = [
        sys.executable,
        "-m",
        "doc_forge",
        "toc",
        "--input-dir",
        str(source),
        "--output",
        str(output),
    ]
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )

    print(f"$ {shlex.join(command)}")
    if result.stdout:
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    if result.stderr:
        print(result.stderr, end="" if result.stderr.endswith("\n") else "\n", file=sys.stderr)
    print(f"退出码：{result.returncode}")
    if result.returncode:
        raise RuntimeError(f"目录生成命令退出码为 {result.returncode}")
    return result


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _links(markdown: str) -> list[dict[str, str | int]]:
    links: list[dict[str, str | int]] = []
    for line in markdown.splitlines():
        match = LINK_RE.match(line)
        if match is not None:
            links.append(
                {
                    "indent": len(match.group("indent")),
                    "label": match.group("label"),
                    "href": match.group("href"),
                }
            )
    return links


def _links_for(links: list[dict[str, str | int]], label: str) -> list[dict[str, str | int]]:
    return [link for link in links if link["label"] == label]


def _require_relative_target(
    link: dict[str, str | int], output: Path, expected: Path, expected_fragment: str | None = None
) -> None:
    target = urlsplit(str(link["href"]))
    _require(not target.scheme and not target.netloc, f"链接不是相对链接：{target.geturl()}")
    resolved = (output.parent / unquote(target.path)).resolve()
    _require(resolved == expected.resolve(), f"链接未指向 {expected}：{target.geturl()}")
    if expected_fragment is not None:
        _require(
            unquote(target.fragment) == expected_fragment,
            f"章节链接锚点错误，应为 #{expected_fragment}，实际为 {target.geturl()}",
        )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="doc-forge-toc-") as temporary:
        work = Path(temporary)
        source = work / "文档"
        output = work / "构建" / "目录.md"
        setup = source / "guides" / "setup.md"
        reference = source / "reference.md"
        headingless = source / "misc" / "plain-page.md"

        setup.parent.mkdir(parents=True)
        headingless.parent.mkdir(parents=True)
        setup.write_text(
            "# Setup Guide\n\n## Install\n\n### Linux\n\n## Install\n",
            encoding="utf-8",
        )
        reference.write_text(
            "# Reference\n\n## Troubleshooting\n\n### Network\n",
            encoding="utf-8",
        )
        headingless.write_text("这篇页面只有正文，没有任何标题。\n", encoding="utf-8")

        result = _run_cli(source, output)
        _require(output.is_file(), f"命令没有生成目录文件：{output}")
        markdown = output.read_text(encoding="utf-8")
        links = _links(markdown)
        _require(bool(links), f"输出中没有可解析的 Markdown 链接：\n{markdown}")

        setup_title = _links_for(links, "Setup Guide")
        _require(bool(setup_title), "目录缺少文档标题“Setup Guide”")
        _require_relative_target(setup_title[0], output, setup)

        install_links = _links_for(links, "Install")
        _require(len(install_links) == 2, f"重复章节应有两个目录链接，实际为 {len(install_links)}")
        install_links.sort(key=lambda link: str(link["href"]))
        expected_anchors = {"install", "install-1"}
        actual_anchors: set[str] = set()
        for link in install_links:
            _require_relative_target(link, output, setup)
            actual_anchors.add(urlsplit(str(link["href"])).fragment)
        _require(
            actual_anchors == expected_anchors,
            f"重复章节锚点应为 {sorted(expected_anchors)}，实际为 {sorted(actual_anchors)}",
        )

        linux_links = _links_for(links, "Linux")
        _require(len(linux_links) == 1, "目录缺少唯一的“Linux”三级章节")
        _require_relative_target(linux_links[0], output, setup, "linux")
        _require(
            int(install_links[0]["indent"]) < int(linux_links[0]["indent"]),
            "三级标题未嵌套在二级标题之下",
        )
        _require(
            int(install_links[0]["indent"]) == int(install_links[1]["indent"]),
            "同级重复标题的目录缩进不一致",
        )

        fallback_links = _links_for(links, "plain-page")
        _require(len(fallback_links) == 1, "无标题页面未使用文件名 plain-page 作为精确回退标题")
        _require_relative_target(fallback_links[0], output, headingless)
        _require(
            not urlsplit(str(fallback_links[0]["href"])).fragment,
            "无标题页面的回退链接不应包含章节锚点",
        )

        reference_title = _links_for(links, "Reference")
        troubleshooting = _links_for(links, "Troubleshooting")
        _require(bool(reference_title), "目录缺少 reference.md 文档链接")
        _require(bool(troubleshooting), "目录缺少 reference.md 章节链接")
        _require_relative_target(reference_title[0], output, reference)
        _require_relative_target(troubleshooting[0], output, reference, "troubleshooting")

        combined_output = result.stdout + "\n" + result.stderr
        located_warnings = [
            line
            for line in combined_output.splitlines()
            if "guides/setup.md" in line and ("警告" in line or "Warning" in line or "第" in line)
        ]
        _require(
            bool(located_warnings),
            f"重复标题警告未包含相对文件路径和行号：\n{combined_output}",
        )
        _require(
            any(re.search(r"(?<!\d)7(?!\d)", line) for line in located_warnings),
            f"重复标题警告未定位到 setup.md 第 7 行：\n{combined_output}",
        )

        print("通过：相对文件链接、章节锚点与层级、无标题回退及带路径行号的重复标题警告。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"目录烟测失败：{error}", file=sys.stderr)
        raise SystemExit(1) from error
