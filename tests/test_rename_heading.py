from __future__ import annotations

from pathlib import Path

import pytest

from doc_forge import cli
from doc_forge.rename_heading import (
    AmbiguousHeadingError,
    apply_rename_heading,
    plan_rename_heading,
)
from doc_forge.link_audit import scan_links


def test_preview_does_not_write_and_apply_updates_confirmed_local_links(tmp_path: Path) -> None:
    target = tmp_path / "guide.md"
    target.write_text(
        "# Guide\n\n## Install\n\n"
        "[In this file](#install)\n"
        "`[code](#install)`\n"
        "```md\n[code fence](#install)\n```\n",
        encoding="utf-8",
    )
    index = tmp_path / "index.md"
    index.write_text(
        "[local](guide.md#install)\n"
        "[external](https://example.com/guide#install)\n"
        "[missing](missing.md#install)\n",
        encoding="utf-8",
    )
    original_target = target.read_text(encoding="utf-8")
    original_index = index.read_text(encoding="utf-8")

    plan = plan_rename_heading(tmp_path, "guide.md", "Install", "Setup")

    assert target.read_text(encoding="utf-8") == original_target
    assert index.read_text(encoding="utf-8") == original_index
    assert plan.document == Path("guide.md")
    assert plan.heading_line == 3
    assert plan.old_anchor == "install"
    assert plan.new_anchor == "setup"
    assert {change.path for change in plan.changes} == {Path("guide.md"), Path("index.md")}
    assert len(plan.warnings) == 2
    assert any("https://example.com/guide#install" in warning for warning in plan.warnings)
    assert any("missing.md#install" in warning for warning in plan.warnings)

    apply_rename_heading(tmp_path, plan)

    updated_target = target.read_text(encoding="utf-8")
    updated_index = index.read_text(encoding="utf-8")
    assert "## Setup" in updated_target
    assert "[In this file](#setup)" in updated_target
    assert "`[code](#install)`" in updated_target
    assert "[code fence](#install)" in updated_target
    assert "[local](guide.md#setup)" in updated_index
    assert "https://example.com/guide#install" in updated_index
    assert "missing.md#install" in updated_index


def test_duplicate_titles_require_line_and_only_selected_heading_is_renamed(tmp_path: Path) -> None:
    document = tmp_path / "guide.md"
    document.write_text(
        "# Guide\n\n## Install\n\nText\n\n## Install\n\n"
        "[first](#install) [second](#install-1)\n",
        encoding="utf-8",
    )

    with pytest.raises(AmbiguousHeadingError) as error:
        plan_rename_heading(tmp_path, "guide.md", "Install", "Setup")

    assert error.value.candidate_lines == (3, 7)
    plan = plan_rename_heading(tmp_path, "guide.md", "Install", "Setup", line=7)
    assert plan.heading_line == 7
    assert plan.old_anchor == "install-1"
    assert plan.new_anchor == "setup"
    assert len(plan.changes) == 1
    apply_rename_heading(tmp_path, plan)

    updated = document.read_text(encoding="utf-8")
    assert updated.count("## Install") == 1
    assert "## Setup" in updated
    assert "[first](#install)" in updated
    assert "[second](#setup)" in updated


def test_renaming_first_duplicate_updates_shifted_sibling_anchor_links(tmp_path: Path) -> None:
    document = tmp_path / "guide.md"
    document.write_text(
        "# Guide\n\n## Install\n\n## Install\n\n"
        "[first](#install) [second](#install-1)\n",
        encoding="utf-8",
    )
    referrer = tmp_path / "index.md"
    referrer.write_text(
        "[first](guide.md#install) [second](guide.md#install-1)\n",
        encoding="utf-8",
    )

    plan = plan_rename_heading(tmp_path, "guide.md", "Install", "Setup", line=3)
    assert plan.old_anchor == "install"
    assert plan.new_anchor == "setup"
    assert "[first](#setup) [second](#install)" in next(
        change.after for change in plan.changes if change.path == Path("guide.md")
    )
    assert "[first](guide.md#setup) [second](guide.md#install)" in next(
        change.after for change in plan.changes if change.path == Path("index.md")
    )

    apply_rename_heading(tmp_path, plan)

    assert scan_links(tmp_path) == []


def test_renaming_heading_to_duplicate_title_moves_existing_anchor_references(
    tmp_path: Path,
) -> None:
    document = tmp_path / "guide.md"
    document.write_text(
        "# Guide\n\n## Install\n\n## Setup\n\n"
        "[install](#install) [setup](#setup)\n",
        encoding="utf-8",
    )

    plan = plan_rename_heading(tmp_path, "guide.md", "Install", "Setup")

    assert plan.old_anchor == "install"
    assert plan.new_anchor == "setup"
    assert "[install](#setup) [setup](#setup-1)" in plan.changes[0].after

    apply_rename_heading(tmp_path, plan)

    assert scan_links(tmp_path) == []


def test_cross_file_rename_preserves_original_unicode_link_path(tmp_path: Path) -> None:
    document = tmp_path / "离线手册.md"
    document.write_text("# 手册\n\n## 检查清单\n", encoding="utf-8")
    referrer = tmp_path / "发布说明.md"
    referrer.write_text("[检查](离线手册.md#检查清单)\n", encoding="utf-8")

    plan = plan_rename_heading(tmp_path, document.name, "检查清单", "归档清单")
    apply_rename_heading(tmp_path, plan)

    assert referrer.read_text(encoding="utf-8") == "[检查](离线手册.md#归档清单)\n"
    assert scan_links(tmp_path) == []


def test_apply_rejects_files_changed_after_preview(tmp_path: Path) -> None:
    document = tmp_path / "guide.md"
    document.write_text("# Guide\n\n## Install\n", encoding="utf-8")
    plan = plan_rename_heading(tmp_path, "guide.md", "Install", "Setup")
    document.write_text("# Guide\n\n## Install\n\nNew content\n", encoding="utf-8")

    with pytest.raises(ValueError, match="预览后文件已变化"):
        apply_rename_heading(tmp_path, plan)

    assert "New content" in document.read_text(encoding="utf-8")


def test_single_line_setext_heading_can_be_renamed(tmp_path: Path) -> None:
    document = tmp_path / "guide.md"
    document.write_text("Guide\n=====\n\n[guide](#guide)\n", encoding="utf-8")

    plan = plan_rename_heading(tmp_path, "guide.md", "Guide", "Overview")
    apply_rename_heading(tmp_path, plan)

    assert document.read_text(encoding="utf-8") == "Overview\n=====\n\n[guide](#overview)\n"


@pytest.mark.parametrize("heading", ["## Install", "Install\n-------"])
@pytest.mark.parametrize(
    ("new_title", "expected_anchor"),
    [("AT&amp;T", "at-amp-t"), ("A &copy; B", "a-copy-b")],
)
def test_rename_preserves_entity_like_plain_title_text(
    tmp_path: Path, heading: str, new_title: str, expected_anchor: str
) -> None:
    document = tmp_path / "guide.md"
    document.write_text(f"# Guide\n\n{heading}\n\n[install](#install)\n", encoding="utf-8")

    plan = plan_rename_heading(tmp_path, document.name, "Install", new_title)

    assert plan.new_anchor == expected_anchor
    apply_rename_heading(tmp_path, plan)

    assert plan_rename_heading(tmp_path, document.name, new_title, new_title).changes == ()
    assert f"[install](#{expected_anchor})" in document.read_text(encoding="utf-8")
    assert scan_links(tmp_path) == []


def test_cli_renames_real_duplicate_heading_and_cross_file_links(
    tmp_path: Path, capsys
) -> None:
    document = tmp_path / "离线手册.md"
    original = (
        "# 手册\n\n## 检查清单\n\n## 检查清单\n\n"
        "[首处](#检查清单) [后处](#检查清单-1)\n"
    )
    document.write_text(original, encoding="utf-8")
    referrer = tmp_path / "发布说明.md"
    original_referrer = "[首处](离线手册.md#检查清单) [后处](离线手册.md#检查清单-1)\n"
    referrer.write_text(original_referrer, encoding="utf-8")
    arguments = [
        "rename-heading", document.name, "检查清单", "归档清单", "--root", str(tmp_path),
    ]

    assert cli.main(arguments) == 2
    assert "候选行号：3、5" in capsys.readouterr().out
    assert document.read_text(encoding="utf-8") == original
    assert referrer.read_text(encoding="utf-8") == original_referrer

    selected_arguments = [*arguments, "--line", "5"]
    assert cli.main(selected_arguments) == 0
    preview = capsys.readouterr().out
    assert "检查清单-1 → 归档清单" in preview
    assert "预览模式未修改任何文件" in preview
    assert document.read_text(encoding="utf-8") == original
    assert referrer.read_text(encoding="utf-8") == original_referrer

    assert cli.main([*selected_arguments, "--apply"]) == 0
    assert "已应用章节重命名" in capsys.readouterr().out
    assert document.read_text(encoding="utf-8") == (
        "# 手册\n\n## 检查清单\n\n## 归档清单\n\n"
        "[首处](#检查清单) [后处](#归档清单)\n"
    )
    assert referrer.read_text(encoding="utf-8") == (
        "[首处](离线手册.md#检查清单) [后处](离线手册.md#归档清单)\n"
    )
    assert scan_links(tmp_path) == []
