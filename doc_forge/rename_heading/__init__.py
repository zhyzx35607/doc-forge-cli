"""Preview and safely apply Markdown heading renames."""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import unquote, urlsplit

from doc_forge.link_audit import parse_markdown_links
from doc_forge.render import MARKDOWN_SUFFIXES, _make_markdown, _set_heading_ids


@dataclass(frozen=True)
class RenameChange:
    """A complete before/after snapshot for one modified Markdown file."""

    path: Path
    before: str
    after: str


@dataclass(frozen=True)
class RenameHeadingPlan:
    """A preview-only plan to rename a heading and confirmed local links."""

    root: Path
    document: Path
    heading_line: int
    old_anchor: str
    new_anchor: str
    changes: tuple[RenameChange, ...]
    warnings: tuple[str, ...]


class AmbiguousHeadingError(ValueError):
    """Raised when a title identifies more than one heading."""

    def __init__(self, message: str, candidate_lines: tuple[int, ...] = ()) -> None:
        super().__init__(message)
        self.candidate_lines = candidate_lines


@dataclass(frozen=True)
class _Heading:
    line: int
    title: str
    anchor: str
    token_map: tuple[int, int]
    markup: str


@dataclass(frozen=True)
class _Edit:
    start: int
    end: int
    replacement: str


_AMBIGUOUS = "原标题对应多个章节，请使用行号指定章节。"


def _validate_path(path: Path, root: Path) -> None:
    if not path.is_relative_to(root):
        raise ValueError(f"文件必须位于文档目录内：{path}")
    if path.resolve() != path:
        raise ValueError(f"路径不能包含符号链接：{path}")


def _headings(text: str) -> list[_Heading]:
    tokens = _make_markdown("zh").parse(text)
    _set_heading_ids(tokens)
    headings: list[_Heading] = []
    for index, token in enumerate(tokens):
        if token.type != "heading_open" or not token.map:
            continue
        inline = tokens[index + 1] if index + 1 < len(tokens) else None
        title = "" if inline is None else _inline_text(inline)
        headings.append(
            _Heading(
                int(token.map[0]) + 1,
                title.strip(),
                str(token.meta["slug"]),
                (int(token.map[0]), int(token.map[1])),
                token.markup,
            )
        )
    return headings


def _inline_text(token) -> str:
    if not token.children:
        return token.content
    return "".join(
        child.content
        for child in token.children
        if child.type in {"text", "code_inline", "html_inline"}
    )


def _line_bounds(text: str, line_number: int) -> tuple[int, int, int]:
    starts = [0]
    starts.extend(index + 1 for index, char in enumerate(text) if char == "\n")
    start = starts[line_number - 1]
    end = starts[line_number] if line_number < len(starts) else len(text)
    content_end = end - 1 if end > start and text[end - 1] == "\n" else end
    if content_end > start and text[content_end - 1] == "\r":
        content_end -= 1
    return start, content_end, end


def _escape_plain_title(title: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~&])", r"\\\1", title)


def _heading_edit(text: str, heading: _Heading, new_title: str) -> _Edit:
    first_line = heading.token_map[0] + 1
    last_line = heading.token_map[1]
    if heading.markup.startswith("#"):
        start, content_end, _ = _line_bounds(text, first_line)
        line = text[start:content_end]
        match = re.match(r"^( {0,3})(#{1,6})(?:[ \t]+|$)", line)
        if match is None or match.group(2) != heading.markup:
            raise ValueError("无法安全定位原标题，请检查 Markdown 标题格式。")
        title_start = start + match.end()
        body = line[match.end():]
        closing = re.search(r"[ \t]+#+[ \t]*$", body)
        if closing is not None:
            title_end = title_start + closing.start()
        else:
            title_end = start + len(line.rstrip(" \t"))
        return _Edit(title_start, title_end, _escape_plain_title(new_title))

    if last_line - first_line != 1:
        raise ValueError("暂不支持跨多行的 setext 标题，请先整理为单行标题。")
    start, content_end, _ = _line_bounds(text, first_line)
    line = text[start:content_end]
    indentation = len(line) - len(line.lstrip(" "))
    title_start = start + indentation
    title_end = start + len(line.rstrip(" \t"))
    return _Edit(title_start, title_end, _escape_plain_title(new_title))


def _apply_edits(text: str, edits: list[_Edit]) -> str:
    ordered = sorted(edits, key=lambda edit: (edit.start, edit.end), reverse=True)
    previous_start = len(text) + 1
    for edit in ordered:
        if edit.end > previous_start or edit.start < 0 or edit.end < edit.start:
            raise ValueError("检测到重叠的 Markdown 更新，未生成计划。")
        text = text[:edit.start] + edit.replacement + text[edit.end:]
        previous_start = edit.start
    return text


def _markdown_documents(root: Path) -> list[Path]:
    return sorted(
        (
            path for path in root.rglob("*")
            if path.suffix.lower() in MARKDOWN_SUFFIXES
            and path.is_file()
            and not path.is_symlink()
            and path.resolve() == path
        ),
        key=lambda path: path.relative_to(root).as_posix().casefold(),
    )


def _read_utf8(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"Markdown 文档不是有效的 UTF-8 文件：{path}") from error


def _link_path(root: Path, document: Path, raw_path: str) -> Path | None:
    decoded = unquote(raw_path)
    candidate = root / decoded.lstrip("/") if decoded.startswith("/") else document.parent / decoded
    candidate = Path(os.path.abspath(candidate))
    if not candidate.is_relative_to(root) or candidate.resolve() != candidate:
        return None
    return candidate


def _rewrite_links(
    root: Path,
    target_document: Path,
    documents: dict[Path, str],
    anchor_changes: dict[str, str],
    heading_edit: _Edit | None,
) -> tuple[dict[Path, list[_Edit]], list[str]]:
    edits_by_document: dict[Path, list[_Edit]] = {}
    warnings: list[str] = []
    seen_warnings: set[tuple[Path, int, str]] = set()
    if not anchor_changes:
        return edits_by_document, warnings

    def warn(source: Path, line: int, url: str) -> None:
        key = (source, line, url)
        if key not in seen_warnings:
            seen_warnings.add(key)
            relative = source.relative_to(root).as_posix()
            warnings.append(f"{relative}:{line} 存在无法确认目标的链接，未自动更新：{url}")

    for source, text in documents.items():
        seen_spans: set[tuple[int, int]] = set()
        for link in parse_markdown_links(text):
            span = (link.start, link.end)
            if span in seen_spans:
                continue
            seen_spans.add(span)
            try:
                parsed = urlsplit(link.url)
            except ValueError:
                if any(f"#{anchor}" in link.url for anchor in anchor_changes):
                    warn(source, link.line, link.url)
                continue
            replacement_anchor = anchor_changes.get(unquote(parsed.fragment))
            if replacement_anchor is None:
                continue
            if parsed.scheme or parsed.netloc:
                warn(source, link.line, link.url)
                continue
            if not parsed.path:
                linked_document = source
            else:
                linked_document = _link_path(root, source, parsed.path)
                if linked_document is None:
                    warn(source, link.line, link.url)
                    continue
            if linked_document != target_document:
                if parsed.path and linked_document.suffix.lower() in MARKDOWN_SUFFIXES and not linked_document.exists():
                    warn(source, link.line, link.url)
                continue
            if source == target_document and heading_edit is not None:
                if link.start < heading_edit.end and heading_edit.start < link.end:
                    continue
            raw_url = text[link.start:link.end]
            marker = raw_url.find("#")
            if marker < 0:
                continue
            replacement = raw_url[: marker + 1] + replacement_anchor
            if replacement != raw_url:
                edits_by_document.setdefault(source, []).append(
                    _Edit(link.start, link.end, replacement)
                )
    return edits_by_document, warnings


def plan_rename_heading(
    root: Path,
    document: str | Path,
    old_title: str,
    new_title: str,
    line: int | None = None,
) -> RenameHeadingPlan:
    """Build a heading/link update plan without writing any files."""
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"文档目录不存在：{root}")
    document = Path(os.path.abspath(root / document))
    _validate_path(document, root)
    if document.suffix.lower() not in MARKDOWN_SUFFIXES:
        raise ValueError("目标文件必须是 Markdown 文档。")
    if not document.is_file():
        raise ValueError(f"Markdown 文档不存在或不是普通文件：{document}")
    if not old_title.strip():
        raise ValueError("原标题不能为空。")
    if not new_title.strip() or "\n" in new_title or "\r" in new_title:
        raise ValueError("新标题必须是非空的单行文本。")
    if line is not None and line < 1:
        raise ValueError("标题行号必须大于 0。")

    original_target = _read_utf8(document)
    matching = [heading for heading in _headings(original_target) if heading.title == old_title.strip()]
    if line is not None:
        matching = [heading for heading in matching if heading.line == line]
        if not matching:
            raise ValueError(f"第 {line} 行没有原标题：{old_title}")
    elif len(matching) > 1:
        raise AmbiguousHeadingError(_AMBIGUOUS, tuple(heading.line for heading in matching))
    elif not matching:
        raise ValueError(f"未找到原标题：{old_title}")
    heading = matching[0]

    target_title = new_title.strip()
    heading_edit = None if target_title == heading.title else _heading_edit(original_target, heading, target_title)
    renamed_target = (
        original_target
        if heading_edit is None
        else _apply_edits(original_target, [heading_edit])
    )
    renamed_headings = _headings(renamed_target)
    renamed_heading = next((item for item in renamed_headings if item.line == heading.line), None)
    if renamed_heading is None:
        raise ValueError("重命名后无法定位标题，请检查 Markdown 格式。")
    renamed_by_line = {item.line: item for item in renamed_headings}
    anchor_changes = {
        original.anchor: renamed_by_line[original.line].anchor
        for original in _headings(original_target)
        if original.line in renamed_by_line
        and original.anchor != renamed_by_line[original.line].anchor
    }

    documents: dict[Path, str] = {}
    for path in _markdown_documents(root):
        documents[path] = _read_utf8(path)
    documents[document] = original_target
    link_edits, warnings = _rewrite_links(
        root,
        document,
        documents,
        anchor_changes,
        heading_edit,
    )

    all_edits: dict[Path, list[_Edit]] = {path: list(edits) for path, edits in link_edits.items()}
    if heading_edit is not None:
        all_edits.setdefault(document, []).append(heading_edit)

    changes: list[RenameChange] = []
    for path in sorted(all_edits, key=lambda item: item.relative_to(root).as_posix().casefold()):
        before = documents[path]
        after = _apply_edits(before, all_edits[path])
        if after != before:
            changes.append(RenameChange(path.relative_to(root), before, after))

    return RenameHeadingPlan(
        root,
        document.relative_to(root),
        heading.line,
        heading.anchor,
        renamed_heading.anchor,
        tuple(changes),
        tuple(warnings),
    )


def _atomic_write(path: Path, content: bytes) -> None:
    stream = NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(content)
        temporary.chmod(path.stat().st_mode)
        temporary.replace(path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def apply_rename_heading(root: Path, plan: RenameHeadingPlan) -> None:
    """Apply a preview only if every changed file still matches its snapshot."""
    root = Path(root).resolve()
    if root != plan.root or not root.is_dir():
        raise ValueError("应用时的文档目录与预览计划不一致。")

    paths: list[tuple[Path, RenameChange]] = []
    for change in plan.changes:
        path = Path(os.path.abspath(root / change.path))
        _validate_path(path, root)
        if not path.is_file():
            raise ValueError(f"预览后文件已变化，请重新预览：{path}")
        if path.read_bytes() != change.before.encode("utf-8"):
            raise ValueError(f"预览后文件已变化，请重新预览：{path}")
        paths.append((path, change))

    with ExitStack() as rollback:
        for path, change in paths:
            _atomic_write(path, change.after.encode("utf-8"))
            rollback.callback(_atomic_write, path, change.before.encode("utf-8"))
        rollback.pop_all()


__all__ = [
    "AmbiguousHeadingError",
    "RenameChange",
    "RenameHeadingPlan",
    "apply_rename_heading",
    "plan_rename_heading",
]
