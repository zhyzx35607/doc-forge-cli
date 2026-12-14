"""Find Markdown pages that have no incoming local Markdown links."""

from __future__ import annotations

from collections.abc import Sequence
import os
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from doc_forge.link_audit import parse_markdown_links
from doc_forge.render import MARKDOWN_SUFFIXES


def _markdown_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for current, directories, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        directories[:] = sorted(
            name for name in directories if not (current_path / name).is_symlink()
        )
        for filename in filenames:
            path = current_path / filename
            if (
                path.suffix.lower() in MARKDOWN_SUFFIXES
                and not path.is_symlink()
                and path.is_file()
            ):
                files.append(path)
    return sorted(files, key=lambda path: path.relative_to(root).as_posix())


def _local_markdown_target(url: str, source: Path, root: Path) -> Path | None:
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme or parsed.netloc or not parsed.path:
        return None

    if parsed.path.startswith("/"):
        target_path = root / unquote(parsed.path).lstrip("/")
    else:
        target_path = source.parent / unquote(parsed.path)
    if target_path.suffix.lower() not in MARKDOWN_SUFFIXES:
        return None
    return target_path.resolve(strict=False)


def scan_orphan_pages(directory: Path) -> list[str]:
    """Return relative POSIX paths for Markdown pages without incoming links."""
    root = Path(directory).resolve()
    if not root.is_dir():
        raise ValueError(f"请指定现有的 Markdown 文档目录：{root}")

    files = _markdown_files(root)
    known_files = {path.resolve(strict=False) for path in files}
    referenced: set[Path] = set()

    for source in files:
        for link in parse_markdown_links(source.read_text(encoding="utf-8")):
            if link.is_image:
                continue
            target = _local_markdown_target(link.url, source, root)
            if (
                target is not None
                and target in known_files
                and target != source.resolve(strict=False)
            ):
                referenced.add(target)

    return sorted(
        path.relative_to(root).as_posix()
        for path in files
        if path.resolve(strict=False) not in referenced
    )


def _inline_code(value: str) -> str:
    runs = re.findall(r"`+", value)
    delimiter = "`" * (max((len(run) for run in runs), default=0) + 1)
    padding = " " if value.startswith("`") or value.endswith("`") else ""
    return f"{delimiter}{padding}{value}{padding}{delimiter}"


def render_markdown_report(paths: Sequence[str]) -> str:
    """Render orphan paths as a concise Simplified Chinese Markdown report."""
    lines = [
        "# Markdown 孤立页面报告",
        "",
        f"检查结果：发现 {len(paths)} 个孤立页面。",
        "",
    ]
    if not paths:
        lines.extend(["未发现孤立页面。", ""])
        return "\n".join(lines)

    for path in paths:
        display_path = path.replace("\r", " ").replace("\n", " ")
        lines.append(f"- {_inline_code(display_path)}")
    lines.append("")
    return "\n".join(lines)
