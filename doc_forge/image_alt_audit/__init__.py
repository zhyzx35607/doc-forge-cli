"""Find Markdown images with empty alternative text."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from doc_forge.link_audit import parse_markdown_links
from doc_forge.render import MARKDOWN_SUFFIXES


@dataclass(frozen=True)
class ImageAltIssue:
    """A Markdown image with empty alternative text and its source location."""

    path: str
    line: int
    url: str
    alt: str


def scan_image_alt(root: Path) -> list[ImageAltIssue]:
    """Report Markdown images whose alternative text is empty or whitespace."""
    root = Path(root).resolve()
    if root.is_file() and root.suffix.lower() in MARKDOWN_SUFFIXES:
        files = [root]
        root = root.parent
    elif root.is_dir():
        files = sorted(
            (
                path
                for path in root.rglob("*")
                if path.suffix.lower() in MARKDOWN_SUFFIXES and path.is_file()
            ),
            key=lambda path: path.relative_to(root).as_posix().casefold(),
        )
    else:
        raise ValueError(f"请指定现有的 Markdown 文件或文档目录：{root}")

    issues: list[ImageAltIssue] = []
    for source in files:
        relative_path = source.relative_to(root).as_posix()
        links = parse_markdown_links(
            source.read_text(encoding="utf-8"), include_malformed=True
        )
        for image in links:
            if image.is_image and not image.text.strip():
                issues.append(
                    ImageAltIssue(
                        relative_path,
                        image.occurrence_line or image.line,
                        image.url,
                        image.text,
                    )
                )
    return issues


__all__ = ["ImageAltIssue", "scan_image_alt"]
