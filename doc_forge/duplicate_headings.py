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


@dataclass(frozen=True)
class HeadingIssue:
    """One heading-structure problem and its source location.

    ``line`` points at the heading that triggered the issue.  Duplicate
    headings retain all matching source lines in ``lines`` so a report can
    show the complete duplicate group while callers that only need one
    location can use ``line``.  A level-jump issue also records the preceding
    heading's level and line for diagnostics.
    """

    path: str
    line: int
    title: str
    kind: str
    level: int | None = None
    previous_level: int | None = None
    previous_line: int | None = None
    lines: tuple[int, ...] = ()
    anchor: str = ""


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


def _markdown_inputs(source: Path) -> tuple[Path, list[tuple[Path, str]]]:
    """Return the root and Markdown files to inspect for a file or directory."""
    path = Path(source).resolve()
    if path.is_file():
        if path.suffix.lower() not in MARKDOWN_SUFFIXES:
            raise ValueError(f"请指定 Markdown 文件或文档目录：{path}")
        return path.parent, [(path, path.name)]
    if path.is_dir():
        return path, [
            (document, document.relative_to(path).as_posix())
            for document in _markdown_files(path)
        ]
    raise ValueError(f"请指定现有的 Markdown 文件或文档目录：{path}")


def _heading_records(path: Path, parser) -> list[tuple[int, int, str, str]]:
    """Parse headings as ``(line, level, title, anchor)`` records."""
    tokens = parser.parse(path.read_text(encoding="utf-8-sig"))
    records: list[tuple[int, int, str, str]] = []
    for index, token in enumerate(tokens):
        if token.type != "heading_open" or not token.map or index + 1 >= len(tokens):
            continue
        inline = tokens[index + 1]
        if inline.type != "inline":
            continue
        title = _inline_text(inline).strip()
        records.append(
            (
                token.map[0] + 1,
                int(token.tag[1:]),
                title,
                _slug(title),
            )
        )
    return records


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
        for line, _level, title, anchor in _heading_records(path, parser):
            headings[anchor][title].append(line)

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


def scan_heading_issues(source: Path) -> list[HeadingIssue]:
    """Scan a Markdown file or directory for heading-level and title issues.

    A level jump is reported when a heading is more than one level deeper than
    the immediately preceding heading in the same document.  The first
    heading establishes the document's starting level and is not itself
    treated as a jump.  Duplicate titles and distinct titles that collapse to
    the same base anchor are reported per document.
    """
    root, documents = _markdown_inputs(source)
    parser = _make_markdown("zh")
    issues: list[HeadingIssue] = []

    for path, relative_path in documents:
        records = _heading_records(path, parser)
        previous: tuple[int, int, str, str] | None = None
        headings: dict[str, dict[str, list[tuple[int, int]]]] = defaultdict(
            lambda: defaultdict(list)
        )

        for line, level, title, anchor in records:
            headings[anchor][title].append((line, level))
            if previous is not None:
                previous_line, previous_level, _previous_title, _previous_anchor = previous
                if level > previous_level + 1:
                    issues.append(
                        HeadingIssue(
                            path=relative_path,
                            line=line,
                            title=title,
                            kind="heading_level_jump",
                            level=level,
                            previous_level=previous_level,
                            previous_line=previous_line,
                            lines=(line,),
                            anchor=anchor,
                        )
                    )
            previous = (line, level, title, anchor)

        for anchor, titles in headings.items():
            colliding_titles = len(titles) > 1
            for title, occurrences in titles.items():
                lines = tuple(line for line, _level in occurrences)
                first_line, first_level = occurrences[0]
                if len(lines) > 1:
                    issues.append(
                        HeadingIssue(
                            path=relative_path,
                            line=first_line,
                            title=title,
                            kind="duplicate_heading",
                            level=first_level,
                            lines=lines,
                            anchor=anchor,
                        )
                    )
                if colliding_titles:
                    issues.append(
                        HeadingIssue(
                            path=relative_path,
                            line=first_line,
                            title=title,
                            kind="possible_anchor_conflict",
                            level=first_level,
                            lines=lines,
                            anchor=anchor,
                        )
                    )

    return sorted(
        issues,
        key=lambda issue: (
            issue.path,
            issue.line,
            issue.kind,
            issue.title,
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


def render_heading_audit_report(issues: Sequence[HeadingIssue]) -> str:
    """Render heading-level and title issues as a concise Markdown report."""
    lines = ["# Markdown 标题结构检查报告", ""]
    if not issues:
        lines.extend(["未发现标题跳级、重复标题或潜在锚点冲突。", ""])
        return "\n".join(lines)

    lines.append(f"发现 {len(issues)} 项标题问题。")
    lines.append("")
    for issue in issues:
        title = _inline_code(issue.title)
        path = _inline_code(issue.path)
        line_numbers = issue.lines or (issue.line,)
        rendered_lines = "、".join(str(line) for line in line_numbers)
        if issue.kind == "heading_level_jump":
            previous = ""
            if issue.previous_level is not None:
                previous = f"，前一个标题为 {issue.previous_level} 级"
                if issue.previous_line is not None:
                    previous += f"（第 {issue.previous_line} 行）"
            level = f"{issue.level} 级" if issue.level is not None else "更深层级"
            lines.append(
                f"- 跳级标题 {title}，位于 {path} 第 {rendered_lines} 行，当前为 {level}标题{previous}。"
            )
        elif issue.kind == "duplicate_heading":
            anchor = _inline_code(issue.anchor)
            lines.append(
                f"- 重复标题 {title}，锚点 {anchor}，位于 {path} 第 {rendered_lines} 行。"
            )
        else:
            anchor = _inline_code(issue.anchor)
            lines.append(
                f"- 潜在锚点冲突 {title}，锚点 {anchor}，位于 {path} 第 {rendered_lines} 行。"
            )
    lines.append("")
    return "\n".join(lines)


__all__ = [
    "HeadingConflict",
    "HeadingIssue",
    "render_duplicate_heading_report",
    "render_heading_audit_report",
    "scan_duplicate_headings",
    "scan_heading_issues",
]

