from __future__ import annotations

from pathlib import Path

from doc_forge.orphan_pages import render_markdown_report, scan_orphan_pages


def test_scan_orphan_pages_ignores_incoming_links_from_the_page_itself(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "guides").mkdir(parents=True)
    (docs / "index.md").write_text(
        "[指南](guides/guide.md?view=full#start)\n", encoding="utf-8"
    )
    (docs / "guides" / "guide.md").write_text(
        "[首页](../index.md#top)\n", encoding="utf-8"
    )
    (docs / "only-self.markdown").write_text(
        "[自己](only-self.markdown#section)\n", encoding="utf-8"
    )
    (docs / "孤立.mdown").write_text("# 没有入链\n", encoding="utf-8")
    (docs / "not-a-page.txt").write_text("not Markdown", encoding="utf-8")

    assert scan_orphan_pages(docs) == ["only-self.markdown", "孤立.mdown"]


def test_scan_orphan_pages_ignores_images_external_links_and_code(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text(
        "![image](image-target.md)\n"
        "[external](https://example.invalid/linked.md)\n"
        "`[inline code](inline-target.md)`\n"
        "```markdown\n"
        "[fenced code](fenced-target.md)\n"
        "```\n",
        encoding="utf-8",
    )
    for filename in (
        "image-target.md",
        "linked.md",
        "inline-target.md",
        "fenced-target.md",
    ):
        (docs / filename).write_text(f"# {filename}\n", encoding="utf-8")

    assert scan_orphan_pages(docs) == [
        "fenced-target.md",
        "image-target.md",
        "index.md",
        "inline-target.md",
        "linked.md",
    ]


def test_scan_orphan_pages_resolves_percent_encoded_paths(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text(
        "[guide](guides/Installation%20Guide.MD?mode=full#setup)\n", encoding="utf-8"
    )
    (docs / "guides").mkdir()
    (docs / "guides" / "Installation Guide.MD").write_text("# Setup\n", encoding="utf-8")

    assert scan_orphan_pages(docs) == ["index.md"]


def test_scan_orphan_pages_does_not_recurse_into_symlinked_directories(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "hidden.md").write_text("# Hidden\n", encoding="utf-8")
    try:
        (docs / "linked").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        return

    assert scan_orphan_pages(docs) == []


def test_render_markdown_report_lists_paths_and_empty_result() -> None:
    report = render_markdown_report(["guides/孤立.md", "intro.md"])

    assert report.startswith("# Markdown 孤立页面报告\n")
    assert "检查结果：发现 2 个孤立页面。" in report
    assert "- `guides/孤立.md`" in report
    assert "- `intro.md`" in report
    assert "未发现孤立页面" in render_markdown_report([])
