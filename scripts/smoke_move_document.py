#!/usr/bin/env python3
"""Exercise document moves through the installed doc-forge CLI."""

import difflib
import hashlib
import json
import re
import shlex
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlsplit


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
IMAGE = "assets/文档流转.svg"
EXPECTED_LINKS = (
    ("项目首页.md", "指南/快速入门.md#准备清单"),
    ("项目首页.md", "指南/快速入门.md#离线验证"),
    ("交付/发布说明.md", "../指南/快速入门.md#离线验证"),
    ("团队/维护/检查记录.md", "../../指南/快速入门.md#代码示例"),
    ("指南/快速入门.md", "../项目首页.md#资料结构"),
    ("指南/快速入门.md", "../交付/发布说明.md#发布步骤"),
    ("指南/快速入门.md", "../团队/维护/检查记录.md#复核步骤"),
    ("指南/快速入门.md", "../assets/文档流转.svg"),
)


def run_cli(*args: str, expected: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
    command = ["doc-forge", *args]
    print(f"$ {shlex.join(command)}")
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    except FileNotFoundError as error:
        raise RuntimeError("请先安装 doc-forge，并确保命令位于 PATH 中。") from error
    output = result.stdout + result.stderr
    if result.returncode not in expected:
        raise RuntimeError(
            f"{shlex.join(command)} 退出码应为 {expected}，实际为 {result.returncode}：\n{output}"
        )
    if output:
        print(output, end="" if output.endswith("\n") else "\n")
    return result


def snapshot(root: Path) -> dict[str, bytes | None]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    }


def print_markdown_diffs(
    before: dict[str, bytes | None], after: dict[str, bytes | None]
) -> None:
    print("应用后的 Markdown 文件差异：")
    changed = [
        path
        for path in sorted(before.keys() | after.keys())
        if before.get(path) != after.get(path)
    ]
    for relative in changed:
        if not relative.lower().endswith(".md"):
            continue
        old = before.get(relative)
        new = after.get(relative)
        old_lines = old.decode("utf-8").splitlines(keepends=True) if old is not None else []
        new_lines = new.decode("utf-8").splitlines(keepends=True) if new is not None else []
        diff = difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"a/{relative}" if old is not None else "/dev/null",
            tofile=f"b/{relative}" if new is not None else "/dev/null",
        )
        print("".join(diff), end="")


def link_audit(
    root: Path,
) -> tuple[set[tuple[str, int, str, str]], list[dict[str, object]]]:
    result = run_cli(
        "link-audit", str(root), "--format", "json", expected=(0, 1)
    )
    try:
        records = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"link-audit 没有输出有效的 JSON：\n{result.stdout}") from error
    if not isinstance(records, list) or not all(isinstance(record, dict) for record in records):
        raise RuntimeError("link-audit JSON 不是预期的链接记录列表。")
    failures = {
        (record["path"], record["line"], record["url"], record["reason"])
        for record in records
        if record.get("reason")
    }
    expected_status = 1 if failures else 0
    if result.returncode != expected_status:
        raise RuntimeError(
            f"link-audit 退出码 {result.returncode} 与失效链接数量 {len(failures)} 不一致。"
        )
    print(f"link-audit 已检查本地链接：{len(records)} 条；失效：{len(failures)} 条。")
    return failures, records


def assert_audited_links(records: list[dict[str, object]]) -> None:
    valid = {
        (record.get("path"), unquote(record["url"]))
        for record in records
        if record.get("reason") is None and isinstance(record.get("url"), str)
    }
    missing = set(EXPECTED_LINKS) - valid
    if missing:
        details = "\n".join(f"{path} -> {url}" for path, url in sorted(missing))
        raise RuntimeError(f"link-audit 未确认以下预期目标与章节锚点：\n{details}")
    for path, url in EXPECTED_LINKS:
        print(f"已验证目标文件及章节片段：{path} -> {url}")


def resolved_link_targets(
    root: Path, records: list[dict[str, object]], moved_document: str
) -> Counter[tuple[str, str, str, str]]:
    root = root.resolve()
    moved_path = (root / moved_document).resolve()
    targets: Counter[tuple[str, str, str, str]] = Counter()
    for record in records:
        if record.get("reason") is not None or not isinstance(record.get("url"), str):
            continue
        source = (root / str(record["path"])).resolve()
        parsed = urlsplit(record["url"])
        if parsed.scheme or parsed.netloc:
            continue
        if parsed.path.startswith("/"):
            target = root / unquote(parsed.path).lstrip("/")
        elif parsed.path:
            target = source.parent / unquote(parsed.path)
        else:
            target = source
        try:
            target_path = target.resolve().relative_to(root).as_posix()
            source_path = source.relative_to(root).as_posix()
        except ValueError as error:
            raise RuntimeError("链接解析到了文档根目录之外，无法比较迁移前后的目标。") from error
        if target.resolve() == moved_path:
            target_path = "@moved-document"
        if source == moved_path:
            source_path = "@moved-document"
        targets[(source_path, target_path, parsed.query, unquote(parsed.fragment))] += 1
    return targets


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
    print("迁移文档的章节、外部链接与代码示例均保持预期内容。")


def assert_moved_image(root: Path, original_image: bytes) -> None:
    document = root / TARGET
    images = re.findall(
        r"!\[[^\]\r\n]*\]\(([^)\s]+)\)", document.read_text(encoding="utf-8")
    )
    if len(images) != 1:
        raise RuntimeError("迁移后 Markdown 未包含预期的唯一图片链接。")
    destination = urlsplit(images[0])
    if destination.scheme or destination.netloc or not destination.path:
        raise RuntimeError("迁移后的图片链接不是本地文件路径。")
    image = (document.parent / unquote(destination.path)).resolve()
    moved_image = image.read_bytes()
    if moved_image != original_image:
        raise RuntimeError("从迁移后 Markdown 链接读取的图片字节发生变化。")
    digest = hashlib.sha256(moved_image).hexdigest()
    print(
        f"迁移后 Markdown 图片可读取且字节未变：{images[0]} "
        f"({len(moved_image)} bytes, sha256={digest})"
    )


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
    print("目标冲突检查通过：来源与已有目标均保持不变。")


def check_markdown_boundaries(work: Path) -> None:
    root = work / "Markdown边界检查"
    root.mkdir()
    source_bytes = "# 原稿\n".encode("utf-8")
    (root / "old.md").write_bytes(source_bytes)
    original = (
        '前文 <span title="x > [伪链接](old.md)"></span> [真实链接](old.md)\n'
        r"\` [转义反引号后的链接](old.md) ` 后续文字"
        "\n"
    )
    referrer = root / "index.md"
    referrer.write_text(original, encoding="utf-8")

    run_cli("move-doc", "old.md", "archive/new.md", "--root", str(root), "--apply")
    expected = original.replace(
        "[真实链接](old.md)", "[真实链接](archive/new.md)"
    ).replace("[转义反引号后的链接](old.md)", "[转义反引号后的链接](archive/new.md)")
    if referrer.read_bytes() != expected.encode("utf-8"):
        raise RuntimeError("HTML 属性中的伪链接被改写，或转义反引号后的真实链接未更新。")
    if (root / "old.md").exists() or (root / "archive/new.md").read_bytes() != source_bytes:
        raise RuntimeError("Markdown 边界检查中的文档未正确迁移。")
    print("Markdown 解析边界检查通过：真实链接更新，HTML 属性伪链接不变。")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="doc-forge-move-") as temporary:
        work = Path(temporary)
        root = shutil.copytree(EXAMPLE, work / "手册")

        failures_before, links_before = link_audit(root)
        if failures_before:
            raise RuntimeError("迁移示例在移动前就有失效链接，不能建立干净基线。")
        resolved_before = resolved_link_targets(root, links_before, SOURCE)
        print("迁移前链接基线干净。")

        before_preview = snapshot(root)
        preview = run_cli("move-doc", SOURCE, TARGET, "--root", str(root))
        for relative in (SOURCE, TARGET, *REFERRERS):
            if relative not in preview.stdout:
                raise RuntimeError(f"预览未列出相关路径：{relative}")
        if snapshot(root) != before_preview:
            raise RuntimeError("预览改动了示例文件或目录。")
        print("预览无写入：临时夹具内所有文件与目录快照保持不变。")

        original_image = (root / IMAGE).read_bytes()
        before_apply = snapshot(root)
        run_cli("move-doc", SOURCE, TARGET, "--root", str(root), "--apply")
        after_apply = snapshot(root)
        print_markdown_diffs(before_apply, after_apply)
        if (root / SOURCE).exists() or not (root / TARGET).is_file():
            raise RuntimeError("应用后文件位置不正确。")
        print(f"应用检查通过：{SOURCE} 已迁入 {TARGET}。")
        assert_expected_links(root)
        assert_moved_image(root, original_image)

        failures_after, audited_links = link_audit(root)
        new_failures = failures_after - failures_before
        if new_failures:
            details = "\n".join(map(str, sorted(new_failures)))
            raise RuntimeError(f"迁移后新增失效链接：\n{details}")
        assert_audited_links(audited_links)
        resolved_after = resolved_link_targets(root, audited_links, TARGET)
        if resolved_after != resolved_before:
            missing = resolved_before - resolved_after
            unexpected = resolved_after - resolved_before
            raise RuntimeError(
                "迁移前后链接解析目标或章节片段不一致：\n"
                f"迁移后缺少：{missing}\n迁移后新增：{unexpected}"
            )
        print(f"迁移前后解析到同一文件及章节片段：{sum(resolved_before.values())} 条。")

        check_conflict(work)
        check_markdown_boundaries(work)
        print("文档移动端到端验证通过。")


if __name__ == "__main__":
    main()
