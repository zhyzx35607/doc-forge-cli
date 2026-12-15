from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from markdown_it import MarkdownIt

from doc_forge.link_audit import parse_markdown_links
from doc_forge.section_extract import (
    apply_extract_sections,
    list_sections,
    plan_extract_sections,
    render_section_list,
)


def test_list_sections_assigns_source_unique_ids_and_ignores_code_headings(
    tmp_path: Path,
) -> None:
    source = tmp_path / "guide.md"
    source.write_text(
        "# Guide\n\n## Install\n\n### Verify\n\nInstall\n-------\n\n"
        "```markdown\n### Fake fenced heading\n```\n\n"
        "    ## Fake indented heading\n\n## Install\n\n"
        "```markdown\n## Fake unclosed heading\n",
        encoding="utf-8",
    )

    sections = list_sections(source)

    assert [(section.id, section.title, section.level) for section in sections] == [
        ("guide", "Guide", 1),
        ("install", "Install", 2),
        ("verify", "Verify", 3),
        ("install-1", "Install", 2),
        ("install-2", "Install", 2),
    ]
    listing = render_section_list(sections)
    assert all(section.id in listing for section in sections)
    assert "Fake fenced heading" not in listing
    assert "Fake indented heading" not in listing
    assert "Fake unclosed heading" not in listing


@pytest.mark.parametrize("heading", ["# Guide\n", "Guide\n=====\n"])
def test_extract_first_section_with_utf8_bom_preserves_source_bytes(
    tmp_path: Path,
    heading: str,
) -> None:
    source = tmp_path / "guide.md"
    original = (
        f"\ufeff{heading}\nFirst section body.\n\n# Later\n\nUnselected section body.\n"
    ).encode("utf-8")
    source.write_bytes(original)
    output = tmp_path / "first-section.md"

    sections = list_sections(source)

    assert [(section.id, section.title, section.level) for section in sections] == [
        ("guide", "Guide", 1),
        ("later", "Later", 1),
    ]
    plan = plan_extract_sections(source, output, ["guide"])
    assert plan.source_content == original

    apply_extract_sections(plan)

    assert output.read_text(encoding="utf-8") == f"{heading}\nFirst section body.\n\n"
    assert source.read_bytes() == original


def test_extract_selection_preserves_source_order_and_deduplicates_nested_sections(
    tmp_path: Path,
) -> None:
    source = tmp_path / "guide.md"
    original = (
        b"# Handbook\n\nPrivate preface.\n\n"
        b"## Install\n\nFirst section.\n\n### Verify\n\nVerification steps.\n\n"
        b"## Install\n\nSecond section.\n\n## Next\n\nUnselected section.\n"
    )
    source.write_bytes(original)
    output = tmp_path / "extracted.md"

    plan = plan_extract_sections(source, output, ["install-1", "verify", "install"])

    assert not output.exists()
    apply_extract_sections(plan)

    extracted = output.read_text(encoding="utf-8")
    assert extracted.index("First section.") < extracted.index("Verification steps.")
    assert extracted.index("Verification steps.") < extracted.index("Second section.")
    assert extracted.count("### Verify") == 1
    assert extracted.count("## Install") == 2
    assert "Private preface." not in extracted
    assert "Unselected section." not in extracted
    assert "# Handbook" not in extracted
    assert source.read_bytes() == original


def test_extracting_a_child_section_does_not_include_parent_or_sibling_body(
    tmp_path: Path,
) -> None:
    source = tmp_path / "guide.md"
    source.write_text(
        "# Guide\n\n## Setup\n\nParent-only instructions.\n\n"
        "### Verify\n\nChild-only checks.\n\n"
        "### Clean up\n\nSibling-only steps.\n",
        encoding="utf-8",
    )
    output = tmp_path / "checks.md"

    apply_extract_sections(plan_extract_sections(source, output, ["verify"]))

    extracted = output.read_text(encoding="utf-8")
    assert "### Verify" in extracted
    assert "Child-only checks." in extracted
    assert "Parent-only instructions." not in extracted
    assert "Sibling-only steps." not in extracted


def test_extract_preserves_fenced_and_indented_code_without_splitting_on_fake_headings(
    tmp_path: Path,
) -> None:
    source = tmp_path / "guide.md"
    source.write_text(
        "# Guide\n\n## Keep\n\nReal section body.\n\n"
        "~~~markdown\n## Fake sibling\n\nFake setext heading\n-------------------\n~~~\n\n"
        "```markdown\n### Fake child\n```\n\n"
        "    ## Fake indented heading\n\n"
        "## Private\n\nPrivate body.\n",
        encoding="utf-8",
    )
    output = tmp_path / "keep.md"

    assert [section.id for section in list_sections(source)] == [
        "guide",
        "keep",
        "private",
    ]
    apply_extract_sections(plan_extract_sections(source, output, ["keep"]))

    extracted = output.read_text(encoding="utf-8")
    assert "Real section body." in extracted
    assert "~~~markdown\n## Fake sibling" in extracted
    assert "Fake setext heading\n-------------------\n~~~" in extracted
    assert "```markdown\n### Fake child\n```" in extracted
    assert "    ## Fake indented heading" in extracted
    assert "Private body." not in extracted


def test_extract_relocates_images_and_relative_files_without_changing_resources(
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    image = source_dir / "media" / "map file.svg"
    image.parent.mkdir()
    image_bytes = b"<svg xmlns=\"http://www.w3.org/2000/svg\"><title>Map</title></svg>"
    image.write_bytes(image_bytes)
    attachment = source_dir / "notes.txt"
    attachment_bytes = b"field notes"
    attachment.write_bytes(attachment_bytes)
    source = source_dir / "guide.md"
    source.write_text(
        "# Guide\n\n## Maps\n\n"
        "![map](media/map%20file.svg?raw=1#view)\n\n"
        "![reference map][map-ref]\n\n"
        "[notes](notes.txt?download=1#top)\n\n"
        "[external](https://example.invalid/guide?q=1#part)\n\n"
        "## Private\n\nPrivate body.\n\n"
        "[map-ref]: media/map%20file.svg?raw=2#detail\n",
        encoding="utf-8",
    )
    output = tmp_path / "delivery" / "nested" / "maps.md"

    apply_extract_sections(plan_extract_sections(source, output, ["maps"]))

    extracted = output.read_text(encoding="utf-8")
    links = parse_markdown_links(extracted)
    image_links = [link for link in links if link.is_image]
    image_link = next(link for link in image_links if urlsplit(link.url).query == "raw=1")
    attachment_link = next(link for link in links if urlsplit(link.url).path.endswith("notes.txt"))
    copied_image = (output.parent / unquote(urlsplit(image_link.url).path)).resolve()
    relocated_attachment = (
        output.parent / unquote(urlsplit(attachment_link.url).path)
    ).resolve()
    assert len(image_links) == 2
    assert copied_image.is_file()
    assert copied_image != image
    assert copied_image.read_bytes() == image_bytes
    assert all(
        (output.parent / unquote(urlsplit(link.url).path)).read_bytes() == image_bytes
        for link in image_links
    )
    assert relocated_attachment == attachment
    assert urlsplit(image_link.url).query == "raw=1"
    assert urlsplit(image_link.url).fragment == "view"
    assert urlsplit(attachment_link.url).query == "download=1"
    assert urlsplit(attachment_link.url).fragment == "top"
    assert image.read_bytes() == image_bytes
    assert attachment.read_bytes() == attachment_bytes
    assert "[map-ref]:" in extracted
    assert "https://example.invalid/guide?q=1#part" in extracted
    assert "Private body." not in extracted


@pytest.mark.parametrize(
    "raw_tail",
    [
        "```text\nraw [fake](missing.md)\n\n\n",
        "<!--\nraw [fake](missing.md)\n\n\n",
        "<pre><code>\nraw [fake](missing.md)\n\n\n",
    ],
    ids=["unclosed-fence", "unclosed-comment", "unclosed-pre"],
)
def test_extract_keeps_references_active_before_unclosed_raw_blocks(
    tmp_path: Path, raw_tail: str
) -> None:
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    image = source_dir / "map.png"
    image.write_bytes(b"map")
    notes = source_dir / "notes.md"
    notes.write_text("notes", encoding="utf-8")
    source = source_dir / "guide.md"
    source.write_text(
        "[map-ref]: map.png\n[notes-ref]: notes.md\n\n"
        "# Guide\n\n## Keep\n\n"
        "![map][map-ref]\n\n[notes][notes-ref]\n\n"
        f"{raw_tail}",
        encoding="utf-8",
    )
    output = tmp_path / "delivery" / "selected.md"

    apply_extract_sections(plan_extract_sections(source, output, ["keep"]))

    extracted = output.read_text(encoding="utf-8")
    links = parse_markdown_links(extracted)
    image_link = next(link for link in links if link.is_image)
    notes_link = next(link for link in links if not link.is_image)
    copied_image = (output.parent / unquote(urlsplit(image_link.url).path)).resolve()
    relocated_notes = (output.parent / unquote(urlsplit(notes_link.url).path)).resolve()

    assert len(links) == 2
    assert copied_image.is_file()
    assert copied_image.read_bytes() == b"map"
    assert relocated_notes == notes
    assert extracted.endswith(raw_tail)
    assert "[map-ref]:" in extracted
    assert "[notes-ref]:" in extracted


def test_extract_carries_list_reference_without_changing_list_code_indentation(
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    notes = source_dir / "notes (draft).md"
    notes.write_text("notes", encoding="utf-8")
    source = source_dir / "guide.md"
    source.write_text(
        "# Guide\n\n## Keep\n\n"
        "- [list-notes]: <notes (draft).md>\n\n"
        "  Reference: [notes][list-notes]\n\n"
        "      preserved code\n\n"
        "  ```text\n  preserved indentation\n  ```\n",
        encoding="utf-8",
    )
    output = tmp_path / "delivery" / "selected.md"

    apply_extract_sections(plan_extract_sections(source, output, ["keep"]))

    extracted = output.read_text(encoding="utf-8")
    links = parse_markdown_links(extracted)
    relocated_notes = (output.parent / unquote(urlsplit(links[0].url).path)).resolve()

    assert len(links) == 1
    assert relocated_notes == notes
    assert "- [list-notes]:" in extracted
    assert "  ```text\n  preserved indentation\n  ```" in extracted
    code_blocks = [token.content for token in MarkdownIt().parse(extracted) if token.type == "code_block"]
    assert code_blocks == ["preserved code\n"]


def test_extract_carries_parenthesized_reference_from_blockquote(
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "source"
    documents = source_dir / "docs"
    documents.mkdir(parents=True)
    notes = documents / "notes)2026.md"
    notes.write_text("notes", encoding="utf-8")
    source = source_dir / "guide.md"
    source.write_text(
        "# Guide\n\n> [manual]: <docs/notes)2026.md>\n\n"
        "## Keep\n\n> See [notes][manual].\n",
        encoding="utf-8",
    )
    output = source_dir / "selected.md"

    apply_extract_sections(plan_extract_sections(source, output, ["keep"]))

    extracted = output.read_text(encoding="utf-8")
    links = parse_markdown_links(extracted)
    relocated_notes = (output.parent / unquote(urlsplit(links[0].url).path)).resolve()

    assert len(links) == 1
    assert not urlsplit(links[0].url).scheme
    assert relocated_notes == notes
    assert "[manual]:" in extracted


def test_extract_treats_dot_relative_colon_filename_as_a_local_path(
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    notes = source_dir / "notes:extra.md"
    notes.write_text("notes", encoding="utf-8")
    source = source_dir / "guide.md"
    source.write_text(
        "# Guide\n\n## Keep\n\n[notes](./notes:extra.md)\n",
        encoding="utf-8",
    )
    output = source_dir / "selected.md"

    apply_extract_sections(plan_extract_sections(source, output, ["keep"]))

    links = parse_markdown_links(output.read_text(encoding="utf-8"))
    relocated_notes = (output.parent / unquote(urlsplit(links[0].url).path)).resolve()

    assert len(links) == 1
    assert not urlsplit(links[0].url).scheme
    assert relocated_notes == notes


def test_extract_rewrites_unselected_heading_links_back_to_source_and_warns(
    tmp_path: Path,
) -> None:
    source = tmp_path / "guide.md"
    source.write_text(
        "# Manual\n\n## Repeat\n\nOmitted first body.\n\n"
        "## Repeat\n\nSelected second body.\n\n"
        "[kept](#repeat-1) [direct](#manual) [reference][back]\n\n"
        "## Private\n\nPrivate body.\n\n"
        "[back]: #repeat\n[unused]: private-secret.md\n",
        encoding="utf-8",
    )
    output = tmp_path / "focus.md"

    plan = plan_extract_sections(source, output, ["repeat-1"])
    apply_extract_sections(plan)

    extracted = output.read_text(encoding="utf-8")
    assert "[kept](#repeat)" in extracted
    assert "[direct](guide.md#manual)" in extracted
    assert "[back]: guide.md#repeat" in extracted
    assert "Omitted first body." not in extracted
    assert "Private body." not in extracted
    assert "private-secret.md" not in extracted
    assert any("#manual" in warning for warning in plan.warnings)
    assert any("#repeat" in warning for warning in plan.warnings)
    assert not any("#repeat-1" in warning for warning in plan.warnings)


def test_extract_renumbers_links_between_multiple_retained_duplicate_headings(
    tmp_path: Path,
) -> None:
    source = tmp_path / "guide.md"
    source.write_text(
        "# Manual\n\n## Repeat\n\nOmitted first body.\n\n"
        "## Repeat\n\nSelected second body.\n\n"
        "[third](#repeat-2) [source](#repeat)\n\n"
        "## Private\n\nPrivate body.\n\n"
        "## Repeat\n\nSelected third body.\n\n[second](#repeat-1)\n",
        encoding="utf-8",
    )
    output = tmp_path / "selected.md"

    plan = plan_extract_sections(source, output, ["repeat-2", "repeat-1"])
    apply_extract_sections(plan)

    extracted = output.read_text(encoding="utf-8")
    assert extracted.index("Selected second body.") < extracted.index(
        "Selected third body."
    )
    assert "[third](#repeat-1)" in extracted
    assert "[second](#repeat)" in extracted
    assert "[source](guide.md#repeat)" in extracted
    assert "Omitted first body." not in extracted
    assert "Private body." not in extracted
    assert not any(
        "#repeat-1" in warning or "#repeat-2" in warning for warning in plan.warnings
    )


def test_extract_carries_shortcut_and_collapsed_references_without_unused_definitions(
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    documents = source_dir / "documents"
    documents.mkdir()
    for name in ("intro", "help", "details"):
        (documents / f"{name}.md").write_text(f"# {name}\n", encoding="utf-8")
    source = source_dir / "guide.md"
    source.write_text(
        "# Guide\n\n## Selected\n\n[intro] [help][] [details][shared]\n\n"
        "## Private\n\nPrivate body.\n\n"
        "[intro]: documents/intro.md\n"
        "[help]: documents/help.md\n"
        "[shared]: documents/details.md\n"
        "[unused]: private-secret.md\n",
        encoding="utf-8",
    )
    output = tmp_path / "delivery" / "selected.md"

    apply_extract_sections(plan_extract_sections(source, output, ["selected"]))

    extracted = output.read_text(encoding="utf-8")
    assert "[intro] [help][] [details][shared]" in extracted
    links = parse_markdown_links(extracted)
    assert len(links) == 3
    assert {
        (output.parent / unquote(urlsplit(link.url).path)).resolve() for link in links
    } == {documents / "intro.md", documents / "help.md", documents / "details.md"}
    assert "[unused]:" not in extracted
    assert "private-secret.md" not in extracted
    assert "Private body." not in extracted


def test_extract_rejects_existing_output_without_overwriting_source_or_output(
    tmp_path: Path,
) -> None:
    source = tmp_path / "guide.md"
    original = "# Guide\n\n## Focus\n\nKeep source.\n"
    source.write_text(original, encoding="utf-8")
    output = tmp_path / "focus.md"
    output.write_text("keep existing output", encoding="utf-8")

    with pytest.raises(ValueError, match="输出目标已存在"):
        plan_extract_sections(source, output, ["focus"])
    with pytest.raises(ValueError):
        plan_extract_sections(source, source, ["focus"])

    assert source.read_text(encoding="utf-8") == original
    assert output.read_text(encoding="utf-8") == "keep existing output"


def test_apply_extract_rechecks_output_created_after_planning(tmp_path: Path) -> None:
    source = tmp_path / "guide.md"
    original = "# Guide\n\n## Focus\n\nKeep source.\n"
    source.write_text(original, encoding="utf-8")
    output = tmp_path / "focus.md"
    plan = plan_extract_sections(source, output, ["focus"])
    output.write_text("keep late output", encoding="utf-8")

    with pytest.raises(ValueError, match="输出目标已存在"):
        apply_extract_sections(plan)

    assert source.read_text(encoding="utf-8") == original
    assert output.read_text(encoding="utf-8") == "keep late output"


def test_extract_sections_cli_lists_and_exports_repeated_section_ids(
    tmp_path: Path,
) -> None:
    source = tmp_path / "guide.md"
    source.write_text(
        "# Guide\n\n## First\n\nFirst body.\n\n"
        "## Second\n\nSecond body.\n",
        encoding="utf-8",
    )
    original = source.read_bytes()

    for list_arguments in ([], ["--list"]):
        listed = subprocess.run(
            [sys.executable, "-m", "doc_forge.cli", "extract-sections", str(source), *list_arguments],
            text=True,
            capture_output=True,
            check=False,
        )

        assert listed.returncode == 0, listed.stdout + listed.stderr
        assert "first" in listed.stdout
        assert "second" in listed.stdout
        assert source.read_bytes() == original
        assert list(tmp_path.iterdir()) == [source]

    output = tmp_path / "selected.md"
    exported = subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "extract-sections",
            str(source),
            "--section",
            "second",
            "--section",
            "first",
            "--out",
            str(output),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert exported.returncode == 0, exported.stdout + exported.stderr
    extracted = output.read_text(encoding="utf-8")
    assert extracted.index("First body.") < extracted.index("Second body.")
    assert source.read_bytes() == original

    invalid_output = tmp_path / "invalid.md"
    invalid = subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "extract-sections",
            str(source),
            "--section",
            "missing",
            "--out",
            str(invalid_output),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert invalid.returncode == 2, invalid.stdout + invalid.stderr
    assert not invalid_output.exists()
    assert source.read_bytes() == original
