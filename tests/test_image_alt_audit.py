from __future__ import annotations

from pathlib import Path

from doc_forge.image_alt_audit import scan_image_alt
from doc_forge.link_audit import parse_markdown_links


def test_image_alt_audit_reports_empty_markdown_alt_text_and_ignores_code(
    tmp_path: Path,
) -> None:
    source = tmp_path / "guide.md"
    source.write_text(
        "![有效说明](valid.png \"title is not alt text\")\n"
        "![](empty.png)\n"
        "![   ](whitespace.png)\n"
        "![**格式** `说明`](formatted.png)\n"
        "`![](inline-code.png)`\n"
        "```markdown\n"
        "![](fenced-code.png)\n"
        "```\n",
        encoding="utf-8",
    )

    issues = scan_image_alt(source)

    assert [(issue.path, issue.line, issue.url, issue.alt) for issue in issues] == [
        ("guide.md", 2, "empty.png", ""),
        ("guide.md", 3, "whitespace.png", ""),
    ]


def test_image_alt_audit_uses_reference_image_occurrence_line(tmp_path: Path) -> None:
    source = tmp_path / "guide.md"
    source.write_text(
        "[empty]: assets/empty.svg \"reference title\"\n"
        "![**说明**][empty]\n"
        "![][empty]\n",
        encoding="utf-8",
    )

    issues = scan_image_alt(source)

    assert [(issue.line, issue.url, issue.alt) for issue in issues] == [
        (3, "assets/empty.svg", "")
    ]
    parsed_images = [
        link for link in parse_markdown_links(source.read_text(encoding="utf-8"))
        if link.is_image
    ]
    assert [(link.line, link.occurrence_line) for link in parsed_images] == [
        (1, 2),
        (1, 3),
    ]


def test_image_alt_audit_scans_markdown_directories_in_path_order(tmp_path: Path) -> None:
    (tmp_path / "b.md").write_text("![](b.png)\n", encoding="utf-8")
    nested = tmp_path / "a"
    nested.mkdir()
    (nested / "image.markdown").write_text("![](a.png)\n", encoding="utf-8")
    (tmp_path / "not-markdown.txt").write_text("![](ignored.png)\n", encoding="utf-8")

    issues = scan_image_alt(tmp_path)

    assert [(issue.path, issue.url) for issue in issues] == [
        ("a/image.markdown", "a.png"),
        ("b.md", "b.png"),
    ]
