from __future__ import annotations

from pathlib import Path

import pytest

from doc_forge.navigation_index import build_navigation_index


def write_document(root: Path, relative: str, content: str) -> Path:
    document = root / relative
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_text(content, encoding="utf-8")
    return document


def test_navigation_index_renders_directory_levels_and_encoded_relative_links(
    tmp_path: Path,
) -> None:
    source = tmp_path / "docs"
    write_document(source, "index.md", "# 首页\n")
    write_document(source, "guides/first steps.md", "---\ntitle: ignored\n---\n\n# 安装 *指南*\n")
    write_document(source, "guides/advanced/参考 & 附录.markdown", "正文\n")
    output = tmp_path / "generated" / "navigation.md"

    result = build_navigation_index(source, output, "团队资料")

    assert result == output
    content = output.read_text(encoding="utf-8")
    assert content.startswith("<!-- doc-forge:navigation-index -->\n\n# 团队资料\n")
    assert "- **guides**\n  - **advanced**" in content
    assert "  - [安装 指南](../docs/guides/first%20steps.md)" in content
    assert "- [首页](../docs/index.md)" in content
    assert content.index("- **guides**") < content.index("- [首页]")
    assert (
        "  - **advanced**\n"
        "    - [参考 & 附录](../docs/guides/advanced/%E5%8F%82%E8%80%83%20%26%20%E9%99%84%E5%BD%95.markdown)"
    ) in content


def test_navigation_index_uses_first_h1_and_falls_back_to_filename(tmp_path: Path) -> None:
    source = tmp_path / "docs"
    write_document(
        source,
        "with-heading.md",
        "```markdown\n# code example\n```\n\n# Actual title\n\n# Later title\n",
    )
    write_document(source, "fallback_name.md", "No heading here.\n")
    output = tmp_path / "nav.md"

    build_navigation_index(source, output)

    content = output.read_text(encoding="utf-8")
    assert "[Actual title](docs/with-heading.md)" in content
    assert r"[fallback\_name](docs/fallback_name.md)" in content
    assert "code example" not in content
    assert "Later title" not in content


def test_navigation_index_includes_nested_sections_with_rendered_anchors(
    tmp_path: Path,
) -> None:
    source = tmp_path / "docs"
    write_document(
        source,
        "guide.md",
        "# Guide\n\n## Setup Steps\n\n### Check `paths`\n\n## Setup Steps\n\n## 安装\n",
    )
    output = tmp_path / "nav.md"

    build_navigation_index(source, output)

    content = output.read_text(encoding="utf-8")
    assert "- [Guide](docs/guide.md)\n" in content
    assert "  - [Setup Steps](docs/guide.md#setup-steps)\n" in content
    assert "    - [Check paths](docs/guide.md#check-paths)\n" in content
    assert "  - [Setup Steps](docs/guide.md#setup-steps-1)\n" in content
    assert "  - [安装](docs/guide.md#%E5%AE%89%E8%A3%85)\n" in content


def test_navigation_index_preserves_heading_depth_when_intermediate_level_is_missing(
    tmp_path: Path,
) -> None:
    source = tmp_path / "docs"
    write_document(source, "guide.md", "# Guide\n\n### Advanced setup\n")
    output = tmp_path / "nav.md"

    build_navigation_index(source, output)

    assert "    - [Advanced setup](docs/guide.md#advanced-setup)\n" in output.read_text(
        encoding="utf-8"
    )


def test_navigation_index_reports_missing_h1_and_duplicate_heading_lines(
    tmp_path: Path,
) -> None:
    source = tmp_path / "docs"
    write_document(source, "nested/fallback_name.md", "## Repeat\n\n## Repeat\n")
    output = tmp_path / "nav.md"
    warnings: list[str] = []

    result = build_navigation_index(source, output, warnings=warnings)

    assert result == output
    assert any(
        warning.startswith("nested/fallback_name.md:1: 未找到一级标题")
        for warning in warnings
    )
    assert any(
        warning.startswith("nested/fallback_name.md:1: 重复标题 'Repeat'")
        and "第 3 行" in warning
        for warning in warnings
    )


def test_navigation_index_excludes_its_own_output_from_source_tree(tmp_path: Path) -> None:
    source = tmp_path / "docs"
    write_document(source, "guide.md", "# Guide\n")
    output = source / "index.md"

    build_navigation_index(source, output)

    content = output.read_text(encoding="utf-8")
    assert "[Guide](guide.md)" in content
    assert "index.md" not in content


def test_navigation_index_updates_its_generated_output(tmp_path: Path) -> None:
    source = tmp_path / "docs"
    document = write_document(source, "guide.md", "# Old title\n")
    output = tmp_path / "nav.md"

    build_navigation_index(source, output)
    document.write_text("# New title\n", encoding="utf-8")
    build_navigation_index(source, output, "Updated")

    content = output.read_text(encoding="utf-8")
    assert content.count("<!-- doc-forge:navigation-index -->") == 1
    assert "# Updated" in content
    assert "[New title](docs/guide.md)" in content
    assert "Old title" not in content


def test_navigation_index_preserves_handwritten_output(tmp_path: Path) -> None:
    source = tmp_path / "docs"
    write_document(source, "guide.md", "# Guide\n")
    output = tmp_path / "nav.md"
    output.write_text("# My handwritten index\n", encoding="utf-8")

    with pytest.raises(ValueError, match="拒绝覆盖"):
        build_navigation_index(source, output)

    assert output.read_text(encoding="utf-8") == "# My handwritten index\n"
