from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

from doc_forge.assemble_handbook import build_handbook
from doc_forge.link_audit import parse_markdown_links


def test_build_handbook_preserves_input_order_and_scopes_duplicate_heading_anchors(
    tmp_path: Path,
) -> None:
    first = tmp_path / "first.md"
    second = tmp_path / "second.md"
    first.write_text(
        "# 第一章\n\n## Topic\n\n[下一章](second.md#topic)\n",
        encoding="utf-8",
    )
    second.write_text(
        "# 第二章\n\n## Topic\n\n[本章主题](#topic)\n",
        encoding="utf-8",
    )
    output = tmp_path / "nested" / "handbook.md"

    result = build_handbook([first, second], output)

    text = result.read_text(encoding="utf-8")
    assert text.index("- [第一章](#%E7%AC%AC%E4%B8%80%E7%AB%A0)") < text.index(
        "- [第二章](#%E7%AC%AC%E4%BA%8C%E7%AB%A0)"
    )
    assert text.index("# 第一章") < text.index("# 第二章")
    links = {link.url for link in parse_markdown_links(text)}
    assert "#topic-1" in links
    assert first.read_text(encoding="utf-8").endswith("[下一章](second.md#topic)\n")
    assert second.read_text(encoding="utf-8").endswith("[本章主题](#topic)\n")


def test_build_handbook_rebases_local_assets_and_keeps_external_urls(
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "source"
    assets = tmp_path / "assets"
    source_dir.mkdir()
    assets.mkdir()
    source = source_dir / "chapter.md"
    image = assets / "map file.svg"
    attachment = assets / "notes.txt"
    image.write_text("<svg />", encoding="utf-8")
    attachment.write_text("attachment", encoding="utf-8")
    source.write_text(
        "# Chapter\n\n"
        "![map](../assets/map%20file.svg?download=1#view)\n\n"
        "[notes](../assets/notes.txt)\n\n"
        "[external](https://example.invalid/guide?q=1#part)\n",
        encoding="utf-8",
    )
    output = tmp_path / "delivery" / "deep" / "handbook.md"

    build_handbook([source], output)

    links = parse_markdown_links(output.read_text(encoding="utf-8"))
    image_link = next(link for link in links if link.is_image)
    notes_link = next(link for link in links if link.url.endswith("notes.txt"))
    external_link = next(link for link in links if link.url.startswith("https:"))
    image_target = (output.parent / unquote(urlsplit(image_link.url).path)).resolve()
    attachment_target = (output.parent / unquote(urlsplit(notes_link.url).path)).resolve()
    assert image_target == image
    assert attachment_target == attachment
    assert urlsplit(image_link.url).query == "download=1"
    assert urlsplit(image_link.url).fragment == "view"
    assert external_link.url == "https://example.invalid/guide?q=1#part"
    assert image.read_text(encoding="utf-8") == "<svg />"
    assert attachment.read_text(encoding="utf-8") == "attachment"


def test_build_handbook_rebases_root_resources_to_nested_output(tmp_path: Path) -> None:
    source_root = tmp_path / "source"
    assets = source_root / "assets"
    assets.mkdir(parents=True)
    source = source_root / "chapter.md"
    resource = assets / "diagram.svg"
    resource.write_text("<svg />", encoding="utf-8")
    source.write_text("![diagram](assets/diagram.svg)\n", encoding="utf-8")
    output = source_root / "build" / "nested" / "handbook.md"

    build_handbook([source], output)

    image = next(
        link
        for link in parse_markdown_links(output.read_text(encoding="utf-8"))
        if link.is_image
    )
    resolved_resource = (output.parent / unquote(urlsplit(image.url).path)).resolve()
    assert resolved_resource == resource


def test_build_handbook_scopes_colliding_reference_labels_and_rewrites_targets(
    tmp_path: Path,
) -> None:
    first = tmp_path / "first.md"
    second = tmp_path / "second.md"
    first.write_text(
        "# First\n\n## Target\n\n[first][shared]\n\n"
        "[shared]: #target\n[shared]: missing-first.md\n",
        encoding="utf-8",
    )
    second.write_text(
        "# Second\n\n## Target\n\n[second][shared]\n\n"
        "[shared]: #target\n[shared]: missing-second.md\n",
        encoding="utf-8",
    )
    output = tmp_path / "handbook.md"

    build_handbook([first, second], output)

    text = output.read_text(encoding="utf-8")
    assert "[first][shared-docforge-1]" in text
    assert "[shared-docforge-1]: #target" in text
    assert "[shared-docforge-1]: missing-first.md" in text
    assert "[second][shared-docforge-2]" in text
    assert "[shared-docforge-2]: #target-1" in text
    assert "[shared-docforge-2]: missing-second.md" in text
    section_links = [
        link.url
        for link in parse_markdown_links(text)
        if link.url in {"#target", "#target-1"}
    ]
    assert section_links == ["#target", "#target-1"]


def test_build_handbook_scopes_colliding_reference_image_labels(
    tmp_path: Path,
) -> None:
    first = tmp_path / "first.md"
    second = tmp_path / "second.md"
    first.write_text(
        "# First\n\n![first image][shared]\n\n[shared]: first.svg\n",
        encoding="utf-8",
    )
    second.write_text(
        "# Second\n\n![second image][shared]\n\n[shared]: second.svg\n",
        encoding="utf-8",
    )
    output = tmp_path / "handbook.md"

    build_handbook([first, second], output)

    text = output.read_text(encoding="utf-8")
    assert "![first image][shared-docforge-1]" in text
    assert "[shared-docforge-1]: first.svg" in text
    assert "![second image][shared-docforge-2]" in text
    assert "[shared-docforge-2]: second.svg" in text
    images = [link.url for link in parse_markdown_links(text) if link.is_image]
    assert images == ["first.svg", "second.svg"]


def test_build_handbook_rejects_empty_duplicate_missing_and_invalid_utf8_sources(
    tmp_path: Path,
) -> None:
    output = tmp_path / "handbook.md"
    source = tmp_path / "source.md"
    source.write_text("# Source\n", encoding="utf-8")

    with pytest.raises(ValueError, match="至少需要一个"):
        build_handbook([], output)
    with pytest.raises(ValueError, match="不能重复"):
        build_handbook([source, source], output)
    with pytest.raises(ValueError, match="不存在"):
        build_handbook([tmp_path / "missing.md"], output)

    invalid = tmp_path / "invalid.md"
    invalid.write_bytes(b"\xff\xfe")
    with pytest.raises(ValueError, match="UTF-8"):
        build_handbook([invalid], output)

    assert not output.exists()


def test_build_handbook_rejects_output_aliases_without_overwriting_source(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.md"
    original = "# Keep this source\n"
    source.write_text(original, encoding="utf-8")

    with pytest.raises(ValueError, match="不能覆盖"):
        build_handbook([source], source)
    assert source.read_text(encoding="utf-8") == original

    alias = tmp_path / "source-alias.md"
    try:
        os.link(source, alias)
    except (NotImplementedError, OSError) as error:
        pytest.skip(f"hard links are unavailable: {error}")

    with pytest.raises(ValueError, match="不能覆盖"):
        build_handbook([source], alias)
    assert source.read_text(encoding="utf-8") == original
    assert alias.read_text(encoding="utf-8") == original
