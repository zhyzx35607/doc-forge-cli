#!/usr/bin/env python3
"""通过已安装的 doc-forge CLI 验证标题重命名示例。"""

import os
import re
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "rename-heading"
DOCUMENT = "离线交付手册.md"
REFERRER = "发布说明.md"
OLD_TITLE = "检查清单"
NEW_TITLE = "归档清单"
OLD_ANCHOR = "#检查清单-1"
NEW_ANCHOR = "#归档清单"
CODE_SAMPLE = (
    "```markdown\n"
    "### 检查清单\n"
    "\n"
    "[归档检查示例](离线交付手册.md#检查清单-1)\n"
    "```"
)


def run_cli(*args: str, expected: int = 0) -> subprocess.CompletedProcess[str]:
    command = ["doc-forge", *args]
    print(f"$ {shlex.join(command)}")
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    except FileNotFoundError as error:
        raise RuntimeError(
            f"无法执行 {' '.join(command)}：请先安装 doc-forge，并确保其位于 PATH。"
        ) from error

    print(f"退出码：{result.returncode}")
    if result.stdout:
        print("stdout:")
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    if result.stderr:
        print("stderr:")
        print(result.stderr, end="" if result.stderr.endswith("\n") else "\n")
    if result.returncode != expected:
        raise RuntimeError(
            f"{' '.join(command)} 退出码应为 {expected}，实际为 {result.returncode}。"
        )
    return result


def snapshot(root: Path) -> dict[str, bytes | None]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    }


def print_documents(title: str, root: Path) -> None:
    print(title)
    for relative in (DOCUMENT, REFERRER):
        print(f"--- {relative} ---")
        print((root / relative).read_text(encoding="utf-8"), end="")


def rename_links_outside_fences(text: str, old_anchor: str, new_anchor: str) -> tuple[str, int]:
    lines = text.splitlines(keepends=True)
    fence_character: str | None = None
    fence_length = 0
    replacements = 0
    updated: list[str] = []
    for line in lines:
        fence_match = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if fence_match:
            marker = fence_match.group(1)
            if fence_character is None:
                fence_character = marker[0]
                fence_length = len(marker)
            elif marker[0] == fence_character and len(marker) >= fence_length:
                fence_character = None
                fence_length = 0
            updated.append(line)
        elif fence_character is None:
            replacements += line.count(old_anchor)
            updated.append(line.replace(old_anchor, new_anchor))
        else:
            updated.append(line)
    return "".join(updated), replacements


def heading_lines_outside_fences(text: str, title: str) -> list[int]:
    fence_character: str | None = None
    fence_length = 0
    matches: list[int] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        fence_match = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if fence_match:
            marker = fence_match.group(1)
            if fence_character is None:
                fence_character = marker[0]
                fence_length = len(marker)
            elif marker[0] == fence_character and len(marker) >= fence_length:
                fence_character = None
                fence_length = 0
            continue
        if fence_character is None and line == f"### {title}":
            matches.append(line_number)
    return matches


def expected_documents(selected_line: int) -> dict[str, bytes]:
    document = (EXAMPLE / DOCUMENT).read_text(encoding="utf-8")
    lines = document.splitlines(keepends=True)
    heading_index = selected_line - 1
    if lines[heading_index].rstrip("\r\n") != f"### {OLD_TITLE}":
        raise RuntimeError(f"夹具第 {selected_line} 行不是预期原标题。")
    ending = lines[heading_index][len(lines[heading_index].rstrip("\r\n")) :]
    lines[heading_index] = f"### {NEW_TITLE}{ending}"
    expected_document, document_replacements = rename_links_outside_fences(
        "".join(lines), OLD_ANCHOR, NEW_ANCHOR
    )
    if document_replacements != 1:
        raise RuntimeError(
            f"预期在文档代码块之外更新 1 个内部锚点，实际为 {document_replacements} 个。"
        )

    referrer = (EXAMPLE / REFERRER).read_text(encoding="utf-8")
    expected_referrer, referrer_replacements = rename_links_outside_fences(
        referrer, OLD_ANCHOR, NEW_ANCHOR
    )
    if referrer_replacements != 1:
        raise RuntimeError(
            f"预期在跨文件引用中更新 1 个锚点，实际为 {referrer_replacements} 个。"
        )
    return {
        DOCUMENT: expected_document.encode("utf-8"),
        REFERRER: expected_referrer.encode("utf-8"),
    }


def main() -> None:
    if not EXAMPLE.is_dir():
        raise RuntimeError(f"找不到重命名示例目录：{EXAMPLE}")

    headings = heading_lines_outside_fences(
        (EXAMPLE / DOCUMENT).read_text(encoding="utf-8"), OLD_TITLE
    )
    if len(headings) != 2:
        raise RuntimeError(f"预期示例中有两个“{OLD_TITLE}”标题，实际找到 {len(headings)} 个。")
    selected_line = headings[1]

    tmpdir = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).expanduser().resolve()
    if not tmpdir.is_dir():
        raise RuntimeError(f"TMPDIR 不存在或不是目录：{tmpdir}")

    with tempfile.TemporaryDirectory(prefix="doc-forge-rename-heading-", dir=tmpdir) as temporary:
        work = Path(temporary).resolve()
        root = shutil.copytree(EXAMPLE, work / "示例")
        if work.parent != tmpdir:
            raise RuntimeError(f"临时夹具不在 TMPDIR 中：{root}")
        print(f"临时夹具：{root}")

        before = snapshot(root)
        print_documents("重命名前相关文件：", root)

        command_args = (
            "rename-heading",
            DOCUMENT,
            OLD_TITLE,
            NEW_TITLE,
            "--root",
            str(root),
            "--line",
            str(selected_line),
        )
        preview = run_cli(*command_args)
        preview_output = preview.stdout + preview.stderr
        required_preview = (
            f"标题行：{selected_line}",
            f"原标题：{OLD_TITLE}",
            f"新标题：{NEW_TITLE}",
            f"锚点：{OLD_ANCHOR.lstrip('#')} → {NEW_ANCHOR.lstrip('#')}",
            f"--- {DOCUMENT}（修改前）",
            f"+++ {DOCUMENT}（修改后）",
            f"-### {OLD_TITLE}",
            f"+### {NEW_TITLE}",
            f"-本手册的两处检查分别是[准备检查](#检查清单)和[归档检查]({OLD_ANCHOR})。",
            f"+本手册的两处检查分别是[准备检查](#检查清单)和[归档检查]({NEW_ANCHOR})。",
            f"--- {REFERRER}（修改前）",
            f"+++ {REFERRER}（修改后）",
            f"-- [归档检查]({DOCUMENT}{OLD_ANCHOR})",
            f"+- [归档检查]({DOCUMENT}{NEW_ANCHOR})",
            "预览模式未修改任何文件",
        )
        for required in required_preview:
            if required not in preview_output:
                raise RuntimeError(f"预览输出缺少预期内容：{required}")
        if snapshot(root) != before:
            raise RuntimeError("预览模式改动了临时夹具中的文件或目录。")
        print(f"预览后快照与预览前完全一致（{len(before)} 个路径）。")

        run_cli(*command_args, "--apply")
        after = snapshot(root)
        expected = dict(before)
        expected.update(expected_documents(selected_line))
        if after != expected:
            changed = sorted(
                path
                for path in set(after) | set(expected)
                if after.get(path) != expected.get(path)
            )
            raise RuntimeError(f"应用后文件内容与预期不符，差异路径：{', '.join(changed)}")

        final_document = (root / DOCUMENT).read_text(encoding="utf-8")
        if CODE_SAMPLE not in final_document:
            raise RuntimeError("代码块中的标题和锚点示例未保持原样。")
        print_documents("应用后相关文件：", root)
        print("应用结果只修改了预期标题及其文内、跨文件锚点；其他内容均保持不变。")

        run_cli("link-audit", str(root))
        print("标题重命名冒烟验证通过。")


if __name__ == "__main__":
    main()
