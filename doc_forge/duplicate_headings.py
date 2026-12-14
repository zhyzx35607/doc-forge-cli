"""Find duplicate Markdown headings and headings with colliding base slugs."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
import os
from pathlib import Path

from doc_forge.render import MARKDOWN_SUFFIXES, _inline_text, _make_markdown, _slug


@dataclass(frozen=True)
class HeadingConflict:
    """A set of matching headings in one document and their source lines.

    ``kind`` is ``duplicate_heading`` for repeated identical titles and
    ``possible_anchor_conflict`` for distinct titles that produce the same
    base slug.
    """

    path: str
    title: str
    anchor: str
    lines: tuple[int, ...]
    kind: str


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


def scan_duplicate_headings(source: Path) -> list[HeadingConflict]:
    """Scan a Markdown directory for duplicate headings and base-slug collisions."""
    root = Path(source).resolve()
    if not root.is_dir():
        raise ValueError(f"请指定现有的 Markdown 文档目录：{root}")

    parser = _make_markdown("zh")
    conflicts: list[HeadingConflict] = []
    for path in _markdown_files(root):
        relative_path = path.relative_to(root).as_posix()
        headings: dict[str, dict[str, list[int]]] = defaultdict(
            lambda: defaultdict(list)
        )
        tokens = parser.parse(path.read_text(encoding="utf-8-sig"))
        for index, token in enumerate(tokens):
            if token.type != "heading_open" or index + 1 >= len(tokens):
                continue
            inline = tokens[index + 1]
            if inline.type != "inline" or not token.map:
                continue
            title = _inline_text(inline)
            anchor = _slug(title)
            headings[anchor][title].append(token.map[0] + 1)

        for anchor, titles in headings.items():
            colliding_titles = len(titles) > 1
            for title, lines in titles.items():
                if len(lines) > 1:
                    conflicts.append(
                        HeadingConflict(
                            path=relative_path,
                            title=title,
                            anchor=anchor,
                            lines=tuple(lines),
                            kind="duplicate_heading",
                        )
                    )
                if colliding_titles:
                    conflicts.append(
                        HeadingConflict(
                            path=relative_path,
                            title=title,
                            anchor=anchor,
                            lines=tuple(lines),
                            kind="possible_anchor_conflict",
                        )
                    )

    return sorted(
        conflicts,
        key=lambda conflict: (
            conflict.path,
            conflict.lines[0],
            conflict.kind,
            conflict.title,
        ),
    )


def _inline_code(value: str) -> str:
    value = value.replace("\r", " ").replace("\n", " ")
    runs = []
    index = 0
    while index < len(value):
        if value[index] != "`":
            index += 1
            continue
        end = index + 1
        while end < len(value) and value[end] == "`":
            end += 1
        runs.append(end - index)
        index = end
    delimiter = "`" * (max(runs, default=0) + 1)
    padding = " " if value.startswith("`") or value.endswith("`") else ""
    return f"{delimiter}{padding}{value}{padding}{delimiter}"


def render_duplicate_heading_report(
    conflicts: Sequence[HeadingConflict],
) -> str:
    """Render heading conflicts as a concise Simplified Chinese Markdown report."""
    lines = ["# Markdown 标题重复与锚点冲突报告", ""]
    if not conflicts:
        lines.extend(["未发现重复标题或潜在锚点冲突。", ""])
        return "\n".join(lines)

    lines.append(f"发现 {len(conflicts)} 项标题冲突。")
    lines.append("")
    for conflict in conflicts:
        if conflict.kind == "duplicate_heading":
            label = "重复标题"
        else:
            label = "潜在锚点冲突"
        title = _inline_code(conflict.title)
        anchor = _inline_code(conflict.anchor)
        path = _inline_code(conflict.path)
        line_numbers = "、".join(str(line) for line in conflict.lines)
        lines.append(
            f"- {label} {title}，锚点 {anchor}，位于 {path} 第 {line_numbers} 行。"
        )
    lines.append("")
    return "\n".join(lines)

