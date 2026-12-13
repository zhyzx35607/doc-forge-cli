#!/usr/bin/env python3
"""Exercise document moves through the installed doc-forge CLI."""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "document_move"
SOURCE = "草稿/旧稿/快速入门.md"
TARGET = "指南/快速入门.md"
REFERRERS = ("项目首页.md", "交付/发布说明.md", "团队/维护/检查记录.md")
OUTBOUND_REWRITES = (
    ("../../项目首页.md", "../项目首页.md"),
    ("../../交付/发布说明.md", "../交付/发布说明.md"),
    ("../../团队/维护/检查记录.md", "../团队/维护/检查记录.md"),
    ("../../assets/文档流转.svg", "../assets/文档流转.svg"),
)


def run_cli(*args: str, expected: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
    command = ["doc-forge", *args]
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    except FileNotFoundError as error:
        raise RuntimeError("请先安装 doc-forge，并确保命令位于 PATH 中。") from error
    output = result.stdout + result.stderr
    if result.returncode not in expected:
        raise RuntimeError(
            f"{' '.join(command)} 退出码应为 {expected}，实际为 {result.returncode}：\n{output}"
        )
    print(f"$ {' '.join(command)}")
    if output:
        print(output, end="" if output.endswith("\n") else "\n")
    return result


def snapshot(root: Path) -> dict[str, bytes | None]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    }


def link_failures(root: Path) -> set[tuple[str, int, str, str]]:
    result = run_cli(
        "link-audit", str(root), "--format", "json", "--only-failed", expected=(0, 1)
    )
    try:
        records = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"link-audit 没有输出有效的 JSON：\n{result.stdout}") from error
    failures = {
        (record["path"], record["line"], record["url"], record["reason"])
        for record in records
    }
    expected_status = 1 if failures else 0
    if result.returncode != expected_status:
        raise RuntimeError(
            f"link-audit 退出码 {result.returncode} 与失效链接数量 {len(failures)} 不一致。"
        )
    print(f"link-audit 失效链接：{len(failures)}")
    return failures


def assert_expected_links(root: Path) -> None:
    for relative in REFERRERS:
        expected = (EXAMPLE / relative).read_bytes().replace(
            SOURCE.encode("utf-8"), TARGET.encode("utf-8")
        )
        if (root / relative).read_bytes() != expected:
            raise RuntimeError(f"入链或锚点被意外改写：{relative}")

    original = (EXAMPLE / SOURCE).read_bytes()
    expected = original
    for old, new in OUTBOUND_REWRITES:
        expected = expected.replace(old.encode("utf-8"), new.encode("utf-8"))
    moved = (root / TARGET).read_bytes()
    if moved != expected:
        raise RuntimeError("迁移文档中的内容、锚点、代码示例或链接改写不符合预期。")

    moved_text = moved.decode("utf-8")
    preserved = (
        "## 准备清单",
        "## 离线验证",
        "## 代码示例",
        "[项目首页](../项目首页.md#资料结构)",
        "[发布步骤](../交付/发布说明.md#发布步骤)",
        "[复核步骤](../团队/维护/检查记录.md#复核步骤)",
        "![文档流转示意图](../assets/文档流转.svg)",
        "[文档格式说明](https://example.org/document-format)",
        'for document in sorted(Path(".").rglob("*.md")):',
        "    print(document.as_posix())",
    )
    for fragment in preserved:
        if fragment not in moved_text:
            raise RuntimeError(f"迁移后文档缺少应保留的内容：{fragment}")


def check_conflict(work: Path) -> None:
    root = shutil.copytree(EXAMPLE, work / "冲突检查")
    source = root / SOURCE
    destination = root / TARGET
    destination.parent.mkdir(parents=True)
    destination_bytes = "保留已有目标文件\n".encode("utf-8")
    destination.write_bytes(destination_bytes)
    before = snapshot(root)
    source_bytes = source.read_bytes()

    result = run_cli(
        "move-doc", SOURCE, TARGET, "--root", str(root), "--apply", expected=(2,)
    )
    if "目标已存在" not in (result.stdout + result.stderr):
        raise RuntimeError("目标冲突时未报告目标已存在。")
    if not source.is_file() or source.read_bytes() != source_bytes:
        raise RuntimeError("目标冲突时来源文件被删除或改写。")
    if not destination.is_file() or destination.read_bytes() != destination_bytes:
        raise RuntimeError("目标冲突时已有目标文件被覆盖或改写。")
    if snapshot(root) != before:
        raise RuntimeError("目标冲突时改动了来源、目标或其他文件。")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="doc-forge-move-") as temporary:
        work = Path(temporary)
        root = shutil.copytree(EXAMPLE, work / "手册")

        failures_before = link_failures(root)
        if failures_before:
            raise RuntimeError("迁移示例在移动前就有失效链接，不能建立干净基线。")

        before_preview = snapshot(root)
        preview = run_cli("move-doc", SOURCE, TARGET, "--root", str(root))
        for relative in (SOURCE, TARGET, *REFERRERS):
            if relative not in preview.stdout:
                raise RuntimeError(f"预览未列出相关路径：{relative}")
        if snapshot(root) != before_preview:
            raise RuntimeError("预览改动了示例文件或目录。")

        run_cli("move-doc", SOURCE, TARGET, "--root", str(root), "--apply")
        if (root / SOURCE).exists() or not (root / TARGET).is_file():
            raise RuntimeError("应用后文件位置不正确。")
        assert_expected_links(root)

        failures_after = link_failures(root)
        new_failures = failures_after - failures_before
        if new_failures:
            details = "\n".join(map(str, sorted(new_failures)))
            raise RuntimeError(f"迁移后新增失效链接：\n{details}")

        check_conflict(work)
        print("文档移动端到端验证通过。")


if __name__ == "__main__":
    main()
