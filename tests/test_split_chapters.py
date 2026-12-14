from __future__ import annotations

from pathlib import Path

import pytest

from doc_forge.split_chapters import apply_split_chapters, plan_split_chapters, render_split_preview


def test_preface_is_in_first_chapter_and_code_headings_are_ignored(tmp_path: Path) -> None:
    source = tmp_path / "guide.md"
    original = (
        "# Guide\n\nPreface stays with the first chapter.\n\n"
        "```markdown\n## Fake fenced heading\n```\n\n"
        "    ## Fake indented heading\n\n"
        "## First\n\nFirst body.\n\n## Second\n\nSecond body.\n"
    ).encode("utf-8")
    source.write_bytes(original)
    output = tmp_path / "split"

    plan = plan_split_chapters(source, output)

    assert [chapter.title for chapter in plan.chapters] == ["First", "Second"]
    assert "2 个章节文件" in render_split_preview(plan)
    assert not output.exists()
    apply_split_chapters(plan)

    first = (output / "chapters" / "first.md").read_text(encoding="utf-8")
    second = (output / "chapters" / "second.md").read_text(encoding="utf-8")
    assert "Preface stays with the first chapter." in first
    assert "## Fake fenced heading" in first
    assert "## Fake indented heading" in first
    assert first.count("\n## First\n") == 1
    assert "## Second" not in first
    assert second.startswith("## Second\n")
    assert source.read_bytes() == original


def test_duplicate_heading_links_use_chapter_local_anchors(tmp_path: Path) -> None:
    source = tmp_path / "guide.md"
    source.write_text(
        "# Guide\n\n## Repeat\n\nSee [later](#repeat-1).\n\n"
        "## Repeat\n\nSee [earlier](#repeat).\n",
        encoding="utf-8",
    )
    output = tmp_path / "split"

    plan = plan_split_chapters(source, output)

    assert [chapter.anchor for chapter in plan.chapters] == ["repeat", "repeat"]
    apply_split_chapters(plan)

    first = (output / "chapters" / "repeat.md").read_text(encoding="utf-8")
    second = (output / "chapters" / "repeat-1.md").read_text(encoding="utf-8")
    index = (output / "index.md").read_text(encoding="utf-8")
    assert "[later](repeat-1.md#repeat)" in first
    assert "[earlier](repeat.md#repeat)" in second
    assert "[Repeat](chapters/repeat.md#repeat)" in index
    assert "[Repeat](chapters/repeat-1.md#repeat)" in index


def test_local_images_are_copied_and_rewritten_relative_to_chapters(tmp_path: Path) -> None:
    source = tmp_path / "guide.md"
    image = tmp_path / "media" / "图 1.svg"
    image.parent.mkdir()
    image_bytes = b"<svg xmlns=\"http://www.w3.org/2000/svg\"><title>Map</title></svg>"
    image.write_bytes(image_bytes)
    source.write_text(
        "# Guide\n\n## Maps\n\n![map][map-image]\n\n"
        "[details](details.md)\n\n"
        "[map-image]: media/%E5%9B%BE%201.svg?raw=1#view\n",
        encoding="utf-8",
    )
    output = tmp_path / "split"

    plan = plan_split_chapters(source, output)
    apply_split_chapters(plan)

    chapter = (output / "chapters" / "maps.md").read_text(encoding="utf-8")
    copied_image = output / "assets" / "图 1.svg"
    assert "![map][map-image]" in chapter
    assert "[details](details.md)" in chapter
    assert "[map-image]: ../assets/%E5%9B%BE%201.svg?raw=1#view" in chapter
    assert copied_image.read_bytes() == image_bytes
    assert image.read_bytes() == image_bytes


def test_cross_chapter_reference_definitions_are_carried_forward_and_rewritten(
    tmp_path: Path,
) -> None:
    source = tmp_path / "guide.md"
    image = tmp_path / "media" / "map.svg"
    image.parent.mkdir()
    image_bytes = b"<svg xmlns=\"http://www.w3.org/2000/svg\"><title>Map</title></svg>"
    image.write_bytes(image_bytes)
    source.write_text(
        "# Guide\n\n## First\n\n![map][map-ref]\n\n[details][details-ref]\n\n"
        "## Second\n\n### Target\n\nDetails live here.\n\n"
        "[map-ref]: media/map.svg\n[details-ref]: #target\n",
        encoding="utf-8",
    )
    output = tmp_path / "split"

    plan = plan_split_chapters(source, output)
    apply_split_chapters(plan)

    first = (output / "chapters" / "first.md").read_text(encoding="utf-8")
    assert "![map][map-ref]" in first
    assert "[details][details-ref]" in first
    assert "[map-ref]: ../assets/map.svg" in first
    assert "[details-ref]: second.md#target" in first
    assert (output / "assets" / "map.svg").read_bytes() == image_bytes


def test_existing_output_file_is_rejected_without_overwrite(tmp_path: Path) -> None:
    source = tmp_path / "guide.md"
    source.write_text("# Guide\n\n## First\n", encoding="utf-8")
    output = tmp_path / "split"
    conflict = output / "chapters" / "first.md"
    conflict.parent.mkdir(parents=True)
    conflict.write_text("keep me", encoding="utf-8")

    with pytest.raises(ValueError, match="输出目标已存在"):
        plan_split_chapters(source, output)

    assert conflict.read_text(encoding="utf-8") == "keep me"


def test_apply_rechecks_collisions_created_after_preview(tmp_path: Path) -> None:
    source = tmp_path / "guide.md"
    source.write_text("# Guide\n\n## First\n", encoding="utf-8")
    output = tmp_path / "split"
    plan = plan_split_chapters(source, output)
    output.mkdir()
    conflict = output / "index.md"
    conflict.write_text("keep me", encoding="utf-8")

    with pytest.raises(ValueError, match="输出目标已存在"):
        apply_split_chapters(plan)

    assert conflict.read_text(encoding="utf-8") == "keep me"
    assert not (output / "chapters").exists()
