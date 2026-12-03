"""Compare the readable pages in two generated Doc Forge handbooks."""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import ClassVar


@dataclass(frozen=True)
class PageChange:
    """A change to one or two handbook pages."""

    kind: str
    old_path: str | None = None
    new_path: str | None = None
    snippets: tuple[str, ...] = ()


@dataclass(frozen=True)
class DiffReport:
    """The page-level changes between two generated handbook builds."""

    changes: list[PageChange]


class _PageText(HTMLParser):
    """Extract page copy while ignoring the generated site chrome."""

    _BLOCKS: ClassVar[set[str]] = {
        "blockquote",
        "br",
        "dd",
        "div",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "li",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "td",
        "th",
        "tr",
        "ul",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_content = False
        self.skip_depth = 0
        self._line: list[str] = []
        self.lines: list[str] = []

    def _flush(self) -> None:
        value = " ".join("".join(self._line).split())
        if value:
            self.lines.append(value)
        self._line.clear()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "main" and "content" in (attributes.get("class") or "").split():
            self.in_content = True
        if not self.in_content:
            return
        if tag in {"script", "style", "footer"}:
            self.skip_depth += 1
        if not self.skip_depth and tag in self._BLOCKS:
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        if not self.in_content:
            return
        if not self.skip_depth and tag in self._BLOCKS:
            self._flush()
        if tag in {"script", "style", "footer"} and self.skip_depth:
            self.skip_depth -= 1
        if tag == "main":
            self._flush()
            self.in_content = False

    def handle_data(self, data: str) -> None:
        if self.in_content and not self.skip_depth:
            self._line.append(data)


def _read_pages(build: Path) -> dict[str, str]:
    if not build.is_dir():
        raise ValueError(f"Handbook build directory does not exist: {build}")

    pages: dict[str, str] = {}
    for path in sorted(build.rglob("*.html"), key=lambda item: item.relative_to(build).as_posix().casefold()):
        if "_docforge" in path.relative_to(build).parts:
            continue
        parser = _PageText()
        parser.feed(path.read_text(encoding="utf-8"))
        if parser.lines:
            pages[path.relative_to(build).as_posix()] = "\n".join(parser.lines)
    if not pages:
        raise ValueError(f"No generated handbook pages found in {build}")
    return pages


def _snippets(old: str, new: str, limit: int = 12) -> tuple[str, ...]:
    diff = list(
        difflib.unified_diff(
            old.splitlines(),
            new.splitlines(),
            fromfile="before",
            tofile="after",
            lineterm="",
            n=1,
        )
    )
    body = [line for line in diff if not line.startswith(("---", "+++"))]
    if len(body) > limit:
        body = body[: limit - 1] + ["... (more changes omitted)"]
    return tuple(body)


def _excerpt(text: str, prefix: str, line_limit: int = 3, char_limit: int = 140) -> tuple[str, ...]:
    lines = [line for line in text.splitlines() if line]
    excerpts = [
        prefix + (line if len(line) <= char_limit else line[: char_limit - 1].rstrip() + "…")
        for line in lines[:line_limit]
    ]
    if len(lines) > line_limit:
        excerpts.append(prefix + "... (more content omitted)")
    return tuple(excerpts)


def compare_builds(old: Path, new: Path) -> DiffReport:
    """Compare two built handbook directories and return page-level changes."""
    old_pages = _read_pages(Path(old).resolve())
    new_pages = _read_pages(Path(new).resolve())
    old_only = set(old_pages) - set(new_pages)
    new_only = set(new_pages) - set(old_pages)
    changes: list[PageChange] = []

    # Identical page copy at a new path is a clear rename, even if navigation changed.
    new_by_text: dict[str, list[str]] = {}
    for path in sorted(new_only):
        new_by_text.setdefault(new_pages[path], []).append(path)
    renamed_old: set[str] = set()
    renamed_new: set[str] = set()
    for old_path in sorted(old_only):
        candidates = new_by_text.get(old_pages[old_path], [])
        new_path = next((path for path in candidates if path not in renamed_new), None)
        if new_path is not None:
            renamed_old.add(old_path)
            renamed_new.add(new_path)
            changes.append(PageChange("renamed", old_path, new_path))

    for path in sorted(old_only - renamed_old):
        changes.append(PageChange("removed", old_path=path, snippets=_excerpt(old_pages[path], "- ")))
    for path in sorted(new_only - renamed_new):
        changes.append(PageChange("added", new_path=path, snippets=_excerpt(new_pages[path], "+ ")))
    for path in sorted(set(old_pages) & set(new_pages)):
        if old_pages[path] != new_pages[path]:
            changes.append(
                PageChange("changed", old_path=path, new_path=path, snippets=_snippets(old_pages[path], new_pages[path]))
            )

    order = {"added": 0, "removed": 1, "renamed": 2, "changed": 3}
    changes.sort(key=lambda change: (order[change.kind], change.old_path or change.new_path or ""))
    return DiffReport(changes)


def render_terminal(report: DiffReport) -> str:
    """Render a concise terminal summary with text snippets."""
    count = len(report.changes)
    if not count:
        return "No page changes."
    noun = "page change" if count == 1 else "page changes"
    lines = [f"{count} {noun}:"]
    labels = {"added": "ADDED", "removed": "REMOVED", "renamed": "RENAMED", "changed": "CHANGED"}
    for change in report.changes:
        if change.kind == "renamed":
            location = f"{change.old_path} -> {change.new_path}"
        else:
            location = change.old_path or change.new_path or ""
        lines.append(f"{labels[change.kind]} {location}")
        lines.extend(f"  {line}" for line in change.snippets)
    return "\n".join(lines)


def render_markdown(report: DiffReport) -> str:
    """Render a Markdown change report suitable for release notes."""
    lines = ["# Handbook changes", ""]
    if not report.changes:
        lines.extend(["No page changes.", ""])
        return "\n".join(lines)

    for change in report.changes:
        if change.kind == "renamed":
            lines.append(f"- Renamed `{change.old_path}` to `{change.new_path}`")
        else:
            path = change.old_path or change.new_path
            lines.append(f"- {change.kind.title()} `{path}`")
        if change.snippets:
            lines.extend(["", "  ```diff"])
            lines.extend(f"  {snippet}" for snippet in change.snippets)
            lines.extend(["  ```", ""])
    if lines[-1] != "":
        lines.append("")
    return "\n".join(lines)


__all__ = ["DiffReport", "PageChange", "compare_builds", "render_markdown", "render_terminal"]
