from __future__ import annotations

import subprocess
from pathlib import Path


def _run_move(root: Path, source: str, target: str, *, apply: bool = False) -> subprocess.CompletedProcess[str]:
    command = ["doc-forge", "move-doc", source, target, "--root", str(root)]
    if apply:
        command.append("--apply")
    return subprocess.run(command, text=True, capture_output=True, check=False)


def test_move_previews_then_rewrites_relative_links_without_touching_code(
    tmp_path: Path,
) -> None:
    root = tmp_path / "手册"
    source = root / "指南" / "章节" / "原页.md"
    source.parent.mkdir(parents=True)
    (root / "指南").mkdir(exist_ok=True)
    (root / "图片").mkdir()
    (root / "索引").mkdir()
    (root / "指南" / "相邻.md").write_text("# 继续\n", encoding="utf-8")
    (root / "图片" / "地图.png").write_bytes(b"image")
    source_text = (
        "# 原页\n\n"
        "## 详解\n\n"
        "此段无关正文应逐字保留。\n\n"
        "[相邻章节](../相邻.md#继续)\n\n"
        "![地图](../../图片/地图.png)\n\n"
        "[外部资料](https://example.invalid/guide?q=1#remote)\n\n"
        "行内代码：`[伪链接](../../不存在.md)`。\n\n"
        "```markdown\n"
        "[代码中的链接](../../也不存在.md)\n"
        "![代码中的图片](../../也不存在.png)\n"
        "```\n"
    )
    source.write_text(source_text, encoding="utf-8")
    inbound = root / "索引" / "导航.md"
    inbound_text = "[原页](../指南/章节/原页.md#详解)\n\n保留的导航说明。\n"
    inbound.write_text(inbound_text, encoding="utf-8")
    unrelated = root / "独立说明.md"
    unrelated_text = "[相邻章节](指南/相邻.md#继续)\n"
    unrelated.write_text(unrelated_text, encoding="utf-8")
    destination = root / "归档" / "深处" / "进一步" / "新指南.md"

    preview = _run_move(
        root, "指南/章节/原页.md", "归档/深处/进一步/新指南.md"
    )

    assert preview.returncode == 0, preview.stdout + preview.stderr
    assert "预览模式未修改任何文件" in preview.stdout
    assert source.read_text(encoding="utf-8") == source_text
    assert inbound.read_text(encoding="utf-8") == inbound_text
    assert unrelated.read_text(encoding="utf-8") == unrelated_text
    assert not destination.parent.exists()

    applied = _run_move(
        root,
        "指南/章节/原页.md",
        "归档/深处/进一步/新指南.md",
        apply=True,
    )

    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert "链接检查完成，未发现失效链接。" in applied.stdout
    assert not source.exists()
    assert destination.is_file()
    moved_text = destination.read_text(encoding="utf-8")
    assert moved_text == source_text.replace(
        "[相邻章节](../相邻.md#继续)",
        "[相邻章节](../../../指南/相邻.md#继续)",
    ).replace(
        "![地图](../../图片/地图.png)",
        "![地图](../../../图片/地图.png)",
    )
    assert inbound.read_text(encoding="utf-8") == (
        "[原页](../归档/深处/进一步/新指南.md#详解)\n\n保留的导航说明。\n"
    )
    assert unrelated.read_text(encoding="utf-8") == unrelated_text


def test_move_rewrites_links_in_all_supported_markdown_extensions(
    tmp_path: Path,
) -> None:
    root = tmp_path / "docs"
    root.mkdir()
    source = root / "old.md"
    source.write_text("# Old\n\n## Details\n", encoding="utf-8")
    markdown = root / "guide.markdown"
    markdown.write_text("[source](old.md#details)\n", encoding="utf-8")
    mdown = root / "notes.MDOWN"
    mdown.write_text("[source](old.md?mode=full#details)\n", encoding="utf-8")
    target = "archive/new.md"

    preview = _run_move(root, "old.md", target)

    assert preview.returncode == 0, preview.stdout + preview.stderr
    assert "将更新 2 条链接。" in preview.stdout
    assert markdown.read_text(encoding="utf-8") == "[source](old.md#details)\n"
    assert mdown.read_text(encoding="utf-8") == "[source](old.md?mode=full#details)\n"
    assert not (root / target).parent.exists()

    applied = _run_move(root, "old.md", target, apply=True)

    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert markdown.read_text(encoding="utf-8") == "[source](archive/new.md#details)\n"
    assert mdown.read_text(encoding="utf-8") == (
        "[source](archive/new.md?mode=full#details)\n"
    )


def test_move_apply_rejects_existing_destination_without_overwriting(
    tmp_path: Path,
) -> None:
    root = tmp_path / "docs"
    root.mkdir()
    source = root / "old.md"
    destination = root / "new.md"
    source.write_text("# Source\n", encoding="utf-8")
    destination.write_text("# Existing destination\n", encoding="utf-8")

    result = _run_move(root, "old.md", "new.md", apply=True)

    assert result.returncode == 2, result.stdout + result.stderr
    assert source.read_text(encoding="utf-8") == "# Source\n"
    assert destination.read_text(encoding="utf-8") == "# Existing destination\n"


def test_move_rejects_paths_outside_root_and_non_markdown_targets(
    tmp_path: Path,
) -> None:
    root = tmp_path / "docs"
    root.mkdir()
    source = root / "old.md"
    outside = tmp_path / "outside.md"
    source.write_text("# Source\n", encoding="utf-8")
    outside.write_text("# Outside\n", encoding="utf-8")

    for source_path, target_path in (
        ("../outside.md", "new.md"),
        ("old.md", "../outside-new.md"),
        ("old.md", "new.txt"),
    ):
        result = _run_move(root, source_path, target_path, apply=True)

        assert result.returncode == 2, result.stdout + result.stderr
        assert source.read_text(encoding="utf-8") == "# Source\n"
        assert outside.read_text(encoding="utf-8") == "# Outside\n"
        assert not (root / "new.md").exists()
        assert not (tmp_path / "outside-new.md").exists()
        assert not (root / "new.txt").exists()


def test_move_preserves_html_attributes_and_rewrites_links_after_escaped_backticks(
    tmp_path: Path,
) -> None:
    root = tmp_path / "docs"
    root.mkdir()
    source = root / "old.md"
    source_text = "# 原页\n\n## 详解\n"
    source.write_text(source_text, encoding="utf-8")
    inbound = root / "index.md"
    inbound_text = (
        '前文 <span title="x > [伪链接](old.md?mode=1#详解)"></span> '
        "[真实链接](old.md?mode=1#详解)\n"
        r"\` [转义反引号后的链接](old.md?mode=1#详解) ` 后续文字" "\n"
    )
    inbound.write_text(inbound_text, encoding="utf-8")
    destination = root / "archive" / "new.md"

    preview = _run_move(root, "old.md", "archive/new.md")

    assert preview.returncode == 0, preview.stdout + preview.stderr
    assert "将更新 2 条链接。" in preview.stdout
    assert source.read_text(encoding="utf-8") == source_text
    assert inbound.read_text(encoding="utf-8") == inbound_text
    assert not destination.parent.exists()

    applied = _run_move(root, "old.md", "archive/new.md", apply=True)

    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert "链接检查完成，未发现失效链接。" in applied.stdout
    assert not source.exists()
    assert destination.read_text(encoding="utf-8") == source_text
    assert inbound.read_text(encoding="utf-8") == (
        '前文 <span title="x > [伪链接](old.md?mode=1#详解)"></span> '
        "[真实链接](archive/new.md?mode=1#详解)\n"
        r"\` [转义反引号后的链接](archive/new.md?mode=1#详解) ` 后续文字" "\n"
    )
