"""Find broken links in a Markdown document or directory."""

from __future__ import annotations

import json
from bisect import bisect_right
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from html import escape
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import SplitResult, unquote, urlsplit
from urllib.request import Request, urlopen

from markdown_it import MarkdownIt
from markdown_it.common.html_re import HTML_TAG_RE
from markdown_it.common.utils import normalizeReference
from markdown_it.helpers import parseLinkDestination, parseLinkTitle
from markdown_it.rules_block.reference import reference as parse_reference_definition
from markdown_it.token import Token

from doc_forge.render import MARKDOWN_SUFFIXES, _make_markdown, _set_heading_ids


@dataclass(frozen=True)
class LinkResult:
    """A checked link and its location, with no reason when the link is valid."""

    path: str
    line: int
    url: str
    reason: str | None
    text: str = ""
    raw_url: str | None = None


LinkIssue = LinkResult


@dataclass(frozen=True)
class MarkdownLinkTarget:
    """A parsed link target and its exact half-open source span."""

    url: str
    start: int
    end: int
    line: int
    is_image: bool = False
    parse_error: bool = False
    text: str = ""
    occurrence_line: int | None = None


def _link_target(token: Token) -> str | None:
    if token.type == "link_open":
        return token.attrGet("href")
    if token.type == "image":
        return token.attrGet("src")
    return None


def _inline_text(tokens: Sequence[Token]) -> str:
    parts: list[str] = []
    for token in tokens:
        if token.type in {"text", "code_inline"}:
            parts.append(token.content)
        elif token.type == "image":
            parts.append(_inline_text(token.children or []) if token.children else token.content)
        elif token.type in {"softbreak", "hardbreak"}:
            parts.append(" ")
    return " ".join("".join(parts).split())


def _link_text(tokens: Sequence[Token]) -> str:
    if not tokens:
        return ""
    if tokens[0].type == "image":
        return _inline_text(tokens)
    if tokens[0].type != "link_open":
        return _inline_text(tokens)

    depth = 1
    contents: list[Token] = []
    for token in tokens[1:]:
        if token.type == "link_open":
            depth += 1
        elif token.type == "link_close":
            depth -= 1
            if depth == 0:
                break
        contents.append(token)
    return _inline_text(contents)


def _is_escaped(text: str, index: int) -> bool:
    backslashes = 0
    index -= 1
    while index >= 0 and text[index] == "\\":
        backslashes += 1
        index -= 1
    return backslashes % 2 == 1


def _skip_code_span(text: str, index: int, end: int) -> int:
    if text[index] != "`":
        return index
    run_end = index + 1
    while run_end < end and text[run_end] == "`":
        run_end += 1
    run = text[index:run_end]
    position = run_end
    while position < end:
        opening = text.find("`", position, end)
        if opening < 0:
            break
        closing_end = opening + 1
        while closing_end < end and text[closing_end] == "`":
            closing_end += 1
        if closing_end - opening == len(run):
            return closing_end
        position = closing_end
    return run_end


def _html_inline_end(text: str, index: int, end: int) -> int | None:
    match = HTML_TAG_RE.match(text[index:end])
    return index + match.end() if match else None


def _closing_bracket(text: str, opening: int, end: int) -> int | None:
    depth = 0
    index = opening
    while index < end:
        if text[index] == "`" and not _is_escaped(text, index):
            index = _skip_code_span(text, index, end)
            continue
        if _is_escaped(text, index):
            index += 1
            continue
        if text[index] == "[":
            depth += 1
        elif text[index] == "]":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return None


def _skip_space(text: str, index: int, end: int) -> int:
    while index < end and text[index] in " \t\r\n":
        index += 1
    return index


def _line_starts(text: str) -> list[int]:
    starts = [0]
    index = 0
    while index < len(text):
        if text[index] == "\r":
            index += 2 if index + 1 < len(text) and text[index + 1] == "\n" else 1
            starts.append(index)
        elif text[index] == "\n":
            index += 1
            starts.append(index)
        else:
            index += 1
    starts.append(len(text))
    return starts


def _destination(text: str, index: int, end: int) -> tuple[int, int, int] | None:
    """Return the URL span without optional angle brackets, plus the next offset."""
    start = _skip_space(text, index, end)
    parsed = parseLinkDestination(text, start, end)
    if not parsed.ok:
        return None
    if text[start] == "<":
        return start + 1, parsed.pos - 1, parsed.pos
    return start, parsed.pos, parsed.pos


def _inline_destination(text: str, opening: int, end: int) -> tuple[int, int, int] | None:
    start = _skip_space(text, opening + 1, end)
    if start < end and text[start] == ")":
        return start, start, start
    destination = _destination(text, opening + 1, end)
    if destination is None:
        return None
    start, target_end, after = destination
    index = _skip_space(text, after, end)
    if index > after and index < end and text[index] != ")":
        title = parseLinkTitle(text, index, end)
        if not title.ok:
            return None
        index = _skip_space(text, title.pos, end)
    if index >= end or text[index] != ")":
        return None
    return start, target_end, index


def _unparsed_destination(text: str, index: int, end: int) -> tuple[int, int]:
    start = _skip_space(text, index, end)
    line_end = end
    for newline in "\r\n":
        newline_index = text.find(newline, start, end)
        if newline_index >= 0:
            line_end = min(line_end, newline_index)
    destination = _destination(text, start, line_end)
    if destination is not None:
        target_start, target_end, after = destination
        title_start = _skip_space(text, after, line_end)
        if title_start == line_end or text[title_start] in "\"'(":
            return target_start, target_end
    if start < line_end and text[start] == "<":
        start += 1
        target_end = start
        while target_end < line_end:
            if text[target_end] == ">" and not _is_escaped(text, target_end):
                break
            target_end += 1
    else:
        target_end = start
        depth = 0
        while target_end < line_end:
            if not _is_escaped(text, target_end):
                if text[target_end] == "(":
                    depth += 1
                elif text[target_end] == ")":
                    if depth == 0:
                        break
                    depth -= 1
            target_end += 1
    while target_end > start and text[target_end - 1] in " \t\r":
        target_end -= 1
    return start, target_end


def _reference_destinations(
    text: str, references: dict, line_starts: list[int]
) -> dict[str, tuple[int, int]]:
    found: dict[str, tuple[int, int]] = {}
    for key, reference in references.items():
        first, last = reference["map"]
        end = line_starts[last]
        opening = text.index("[", line_starts[first], end)
        closing = _closing_bracket(text, opening, end)
        if closing is not None:
            destination = _destination(text, closing + 2, end)
            if destination:
                found[key] = destination[:2]
    return found


def _inline_source_view(text: str, token: Token, line_starts: list[int]) -> str:
    """Mask block-container prefixes while retaining original source offsets."""
    view = list(text)
    if not token.map:
        return text

    source_lines = token.content.split("\n")
    first_line, last_line = token.map
    for offset, content_line in enumerate(source_lines):
        line = first_line + offset
        if line >= last_line:
            break
        line_start = line_starts[line]
        line_end = line_starts[line + 1]
        if line_end > line_start and text[line_end - 1] == "\n":
            line_end -= 1
            if line_end > line_start and text[line_end - 1] == "\r":
                line_end -= 1
        elif line_end > line_start and text[line_end - 1] == "\r":
            line_end -= 1

        if not content_line:
            continue
        content_start = text.find(content_line, line_start, line_end)
        if content_start > line_start:
            view[line_start:content_start] = " " * (content_start - line_start)

    return "".join(view)


def parse_markdown_links(text: str, *, include_malformed: bool = False) -> list[MarkdownLinkTarget]:
    """Parse links and images, retaining the source span of each destination.

    Offsets are Python string offsets and ``end`` is exclusive. For reference
    links the span points to the destination in the reference definition, so
    repeated uses intentionally share a span. Code blocks and code spans are
    ignored by MarkdownIt before source locations are resolved.
    Malformed destinations are included only when explicitly requested.
    """
    line_starts = _line_starts(text)
    parser = MarkdownIt()
    reference_prefixes: list[tuple[int, int]] = []
    normalized_line_starts = _line_starts(text.replace("\r\n", "\n").replace("\r", "\n"))

    def parse_reference_with_source_offsets(state, start_line, end_line, silent):
        matched = parse_reference_definition(state, start_line, end_line, silent)
        if matched and not silent:
            for line in range(start_line, state.line):
                if line >= len(line_starts) - 1 or line >= len(normalized_line_starts) - 1:
                    continue
                line_start = line_starts[line]
                normalized_line_start = normalized_line_starts[line]
                content_start = line_start + (
                    state.bMarks[line] + state.tShift[line] - normalized_line_start
                )
                if line_start < content_start <= line_starts[line + 1]:
                    reference_prefixes.append((line_start, content_start))
        return matched

    parser.block.ruler.at("reference", parse_reference_with_source_offsets)
    environment: dict[str, object] = {}
    tokens = parser.parse(text, environment)
    references = environment.get("references", {})
    if not isinstance(references, dict):
        references = {}

    reference_view = list(text)
    for start, end in reference_prefixes:
        reference_view[start:end] = " " * (end - start)
    definition_spans = _reference_destinations("".join(reference_view), references, line_starts)
    found: list[MarkdownLinkTarget] = []
    malformed_definitions: dict[str, MarkdownLinkTarget] = {}
    unresolved_references: list[tuple[str, bool, str, int]] = []

    def source_text(value: str) -> str:
        inline = parser.parseInline(value, {"references": references})[0]
        return _inline_text(inline.children or [])

    def malformed_candidate(
        source: str,
        target_span: tuple[int, int],
        is_image: bool,
        label: str = "",
        occurrence_start: int | None = None,
    ) -> MarkdownLinkTarget:
        start, end = target_span
        line = bisect_right(line_starts, min(start, len(text) - 1))
        occurrence_line = (
            bisect_right(line_starts, occurrence_start)
            if occurrence_start is not None
            else line
        )
        return MarkdownLinkTarget(
            source[start:end], start, end, line, is_image, True, label, occurrence_line
        )

    def add_candidate(
        snippet: str,
        target_span: tuple[int, int],
        is_image: bool = False,
        occurrence_start: int | None = None,
    ) -> bool:
        inline = parser.parseInline(snippet, {"references": references})[0]
        candidate = inline.children[0] if inline.children else None
        target = _link_target(candidate) if candidate is not None else None
        if target is None or not expected[(target, is_image)]:
            return False
        expected[(target, is_image)] -= 1
        start, end = target_span
        occurrence_line = (
            bisect_right(line_starts, occurrence_start)
            if occurrence_start is not None
            else bisect_right(line_starts, start)
        )
        found.append(
            MarkdownLinkTarget(
                target,
                start,
                end,
                bisect_right(line_starts, start),
                is_image,
                False,
                _link_text(inline.children or []),
                occurrence_line,
            )
        )
        return True

    for token in tokens:
        if token.type != "inline" or not token.map:
            continue
        expected = Counter(
            (target, child.type == "image")
            for child in token.children or []
            if (target := _link_target(child)) is not None
        )
        if not expected and not include_malformed:
            continue
        start = line_starts[token.map[0]]
        end = line_starts[token.map[1]]
        content_lines = token.content.splitlines()
        scan_text = _inline_source_view(text, token, line_starts)
        destination_ends: dict[int, int] = {}
        link_labels: list[tuple[int, int]] = []
        index = start
        while index < end:
            if include_malformed and index in destination_ends:
                index = destination_ends[index]
                continue
            if scan_text[index] == "`" and not _is_escaped(scan_text, index):
                index = _skip_code_span(scan_text, index, end)
                continue
            if scan_text[index] == "<" and not _is_escaped(scan_text, index):
                close = scan_text.find(">", index + 1, end)
                if close >= 0 and add_candidate(scan_text[index : close + 1], (index + 1, close)):
                    index = close + 1
                    continue
                html_end = _html_inline_end(scan_text, index, end)
                if html_end is not None:
                    index = html_end
                    continue

            image = scan_text[index] == "!" and index + 1 < end and scan_text[index + 1] == "["
            opening = index + 1 if image else index
            image_label = opening == index and index > start and scan_text[index - 1] == "!"
            if scan_text[opening] == "[" and not image_label and not _is_escaped(scan_text, opening):
                closing = _closing_bracket(scan_text, opening, end)
                if closing is not None:
                    after = closing + 1
                    if after < end and scan_text[after] == "(":
                        destination = _inline_destination(scan_text, after, end)
                        if destination is not None:
                            target_start, target_end, link_end = destination
                            snippet_start = index if image else opening
                            added = add_candidate(
                                scan_text[snippet_start : link_end + 1],
                                (target_start, target_end),
                                image,
                                snippet_start,
                            )
                            if include_malformed:
                                destination_ends[after] = link_end + 1
                                if added:
                                    link_labels.append((opening, closing))
                        elif include_malformed and (
                            image or not any(first < opening < last for first, last in link_labels)
                        ):
                            snippet_start = index if image else opening
                            found.append(
                                malformed_candidate(
                                    scan_text,
                                    _unparsed_destination(scan_text, after + 1, end),
                                    image,
                                    source_text(scan_text[opening + 1 : closing]),
                                    snippet_start,
                                )
                            )
                    else:
                        reference_end = after
                        label = scan_text[opening + 1 : closing]
                        reference_key = normalizeReference(label)
                        if after < end and scan_text[after] == "[":
                            reference_close = _closing_bracket(scan_text, after, end)
                            if reference_close is not None:
                                explicit_label = scan_text[after + 1 : reference_close]
                                reference_key = normalizeReference(explicit_label or label)
                                reference_end = reference_close + 1
                        if reference_key in definition_spans:
                            snippet_start = index if image else opening
                            add_candidate(
                                scan_text[snippet_start:reference_end],
                                definition_spans[reference_key],
                                image,
                                snippet_start,
                            )
                        elif include_malformed:
                            line_index = bisect_right(line_starts, opening) - 1 - token.map[0]
                            is_definition = (
                                not image
                                and after < end
                                and scan_text[after] == ":"
                                and 0 <= line_index < len(content_lines)
                                and content_lines[line_index].lstrip().startswith(scan_text[opening : after + 1])
                            )
                            if is_definition and reference_key:
                                malformed_definitions.setdefault(
                                    reference_key,
                                    malformed_candidate(
                                        scan_text,
                                        _unparsed_destination(scan_text, after + 1, end),
                                        False,
                                    ),
                                )
                            else:
                                unresolved_references.append(
                                    (
                                        reference_key,
                                        image,
                                        source_text(scan_text[opening + 1 : closing]),
                                        index if image else opening,
                                    )
                                )
            index += 1

    for reference_key, is_image, label, occurrence_start in unresolved_references:
        if reference_key in malformed_definitions:
            definition = malformed_definitions[reference_key]
            found.append(
                malformed_candidate(
                    text,
                    (definition.start, definition.end),
                    is_image,
                    label,
                    occurrence_start,
                )
            )

    return sorted(found, key=lambda item: (item.start, item.end, item.line, item.url))


def _http_status(url: str, method: str, timeout: float) -> tuple[int | None, str | None]:
    request = Request(url, method=method, headers={"User-Agent": "DocForge-LinkAudit/1.0"})
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, None
    except HTTPError as error:
        status = error.code
        error.close()
        if method == "HEAD" and status in {405, 501}:
            return _http_status(url, "GET", timeout)
        return status, None
    except (URLError, TimeoutError, OSError, ValueError) as error:
        detail = error.reason if isinstance(error, URLError) else error
        return None, f"网络请求失败：{detail}"


def _web_issue(url: str, timeout: float) -> str | None:
    try:
        parsed = urlsplit(url)
        if not parsed.hostname:
            return "网址格式无效"
    except ValueError:
        return "网址格式无效"

    status, failure = _http_status(url, "HEAD", timeout)
    if failure:
        return failure
    if status is not None and status >= 400:
        return f"HTTP 状态码 {status}"
    return None


def _local_issue(
    parsed: SplitResult,
    source: Path,
    root: Path,
    check_anchors: bool,
    anchor_cache: dict[Path, set[str]],
) -> str | None:
    if not parsed.path:
        if check_anchors and parsed.fragment:
            return _anchor_issue(source, parsed.fragment, anchor_cache)
        return None
    relative_path = Path(unquote(parsed.path).lstrip("/"))
    target = (root / relative_path) if parsed.path.startswith("/") else (source.parent / relative_path)
    if not target.exists():
        return "目标文件不存在"
    if (
        check_anchors
        and parsed.fragment
        and target.is_file()
        and target.suffix.lower() in MARKDOWN_SUFFIXES
    ):
        return _anchor_issue(target, parsed.fragment, anchor_cache)
    return None


def _heading_anchors(path: Path) -> set[str]:
    markdown = _make_markdown("zh")
    tokens = markdown.parse(path.read_text(encoding="utf-8"))
    return _set_heading_ids(tokens)[1]


def _anchor_issue(target: Path, fragment: str, anchor_cache: dict[Path, set[str]]) -> str | None:
    if target not in anchor_cache:
        anchor_cache[target] = _heading_anchors(target)
    if unquote(fragment) not in anchor_cache[target]:
        return "标题锚点不存在"
    return None


def scan_links(
    root: Path,
    check_web: bool = False,
    timeout: float = 5.0,
    check_anchors: bool = True,
    *,
    include_valid: bool = False,
) -> list[LinkResult]:
    """Report broken Markdown links, optionally including successful checks."""
    root = Path(root).resolve()
    if root.is_file() and root.suffix.lower() in MARKDOWN_SUFFIXES:
        files = [root]
        root = root.parent
    elif root.is_dir():
        files = sorted(
            (path for path in root.rglob("*") if path.suffix.lower() in MARKDOWN_SUFFIXES and path.is_file()),
            key=lambda path: path.relative_to(root).as_posix().casefold(),
        )
    else:
        raise ValueError(f"请指定现有的 Markdown 文件或文档目录：{root}")
    web_cache: dict[str, str | None] = {}
    anchor_cache: dict[Path, set[str]] = {}
    results: list[LinkResult] = []
    for source in files:
        relative_path = source.relative_to(root).as_posix()
        source_text = source.read_text(encoding="utf-8")
        links = parse_markdown_links(source_text, include_malformed=True)
        seen_links: set[tuple[str, int, int, int, bool, bool]] = set()
        for link in links:
            identity = (link.url, link.start, link.end, link.line, link.is_image, link.parse_error)
            if identity in seen_links:
                continue
            seen_links.add(identity)
            raw_url = source_text[link.start : link.end]
            if link.parse_error:
                results.append(
                    LinkResult(
                        relative_path, link.line, link.url, "链接目标无法解析", link.text, raw_url
                    )
                )
                continue
            try:
                parsed = urlsplit(link.url)
            except ValueError:
                reason = "链接格式无效"
            else:
                if parsed.scheme or parsed.netloc:
                    if not check_web or parsed.scheme not in {"", "http", "https"}:
                        continue
                    url = link.url if parsed.scheme else f"https:{link.url}"
                    if url not in web_cache:
                        web_cache[url] = _web_issue(url, timeout)
                    reason = web_cache[url]
                else:
                    reason = _local_issue(parsed, source, root, check_anchors, anchor_cache)
            if reason or include_valid:
                results.append(
                    LinkResult(relative_path, link.line, link.url, reason, link.text, raw_url)
                )
    return results


def render_terminal(issues: Sequence[LinkResult]) -> str:
    """Render a concise Simplified Chinese terminal result."""
    if not issues:
        return "链接检查完成，未发现失效链接。"

    lines = [f"链接检查完成，发现 {len(issues)} 个失效链接。"]
    for issue in issues:
        target = unquote(issue.url)
        if not target.isprintable():
            target = issue.url
        raw_target = issue.raw_url if issue.raw_url is not None else issue.url
        if target and not target.isprintable():
            target = repr(target)
        if raw_target and not raw_target.isprintable():
            raw_target = repr(raw_target)
        if raw_target != target:
            target += f"（原始链接：{raw_target}）"
        label = issue.text or "（无链接文本）"
        if not label.isprintable():
            label = repr(label)
        lines.append(f"{issue.path}:{issue.line}  {label} → {target}  {issue.reason}")
    return "\n".join(lines)


def render_markdown(issues: Sequence[LinkResult]) -> str:
    """Render a Simplified Chinese Markdown report."""
    lines = ["# Markdown 链接检查报告", "", f"检查结果：发现 {len(issues)} 个失效链接。", ""]
    if not issues:
        lines.extend(["未发现失效链接。", ""])
        return "\n".join(lines)

    lines.extend(
        [
            "| 文件 | 行号 | 链接文本 | 目标 | 状态 | 原因 |",
            "| --- | ---: | --- | --- | --- | --- |",
        ]
    )
    for issue in issues:
        path = issue.path.replace("|", "\\|").replace("\n", " ")
        text = escape(issue.text.replace("|", "\\|").replace("\n", " "), quote=False)
        url = issue.url.replace("|", "\\|").replace("\n", " ")
        reason = (issue.reason or "").replace("|", "\\|").replace("\n", " ")
        lines.append(f"| `{path}` | {issue.line} | {text} | `{url}` | 失效 | {reason} |")
    lines.append("")
    return "\n".join(lines)


def render_json(issues: Sequence[LinkResult]) -> str:
    """Render a UTF-8-friendly JSON array of checked links."""
    records = [
        {
            "path": issue.path,
            "line": issue.line,
            "text": issue.text,
            "url": issue.url,
            "reason": issue.reason,
        }
        for issue in issues
    ]
    return json.dumps(records, ensure_ascii=False, indent=2) + "\n"


def render_html(issues: Sequence[LinkResult]) -> str:
    """Render a self-contained Simplified Chinese HTML report."""
    failed_count = sum(issue.reason is not None for issue in issues)
    lines = [
        "<!doctype html>",
        '<html lang="zh-CN">',
        "<head>",
        '  <meta charset="utf-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1">',
        "  <title>Markdown 链接检查报告</title>",
        "  <style>",
        "    :root { color-scheme: light; font-family: system-ui, sans-serif; }",
        "    body { margin: 2rem auto; max-width: 72rem; padding: 0 1rem; color: #202124; }",
        "    h1 { font-size: 1.6rem; }",
        "    table { border-collapse: collapse; width: 100%; }",
        "    th, td { border: 1px solid #d0d7de; padding: .55rem .7rem; text-align: left; vertical-align: top; }",
        "    th { background: #f6f8fa; }",
        "    code { overflow-wrap: anywhere; }",
        "  </style>",
        "</head>",
        "<body>",
        "  <h1>Markdown 链接检查报告</h1>",
        f"  <p>检查结果：发现 {failed_count} 个失效链接。</p>",
    ]
    if failed_count == 0:
        lines.append("  <p>未发现失效链接。</p>")
    if issues:
        lines.extend(
            [
                "  <table>",
                "    <thead><tr><th>文件</th><th>行号</th><th>链接文本</th><th>目标</th><th>原因</th></tr></thead>",
                "    <tbody>",
            ]
        )
        for issue in issues:
            reason = issue.reason or "有效"
            lines.append(
                "      <tr>"
                f"<td><code>{escape(issue.path, quote=True)}</code></td>"
                f"<td>{escape(str(issue.line), quote=True)}</td>"
                f"<td>{escape(issue.text, quote=True)}</td>"
                f"<td><code>{escape(issue.url, quote=True)}</code></td>"
                f"<td>{escape(reason, quote=True)}</td>"
                "</tr>"
            )
        lines.extend(["    </tbody>", "  </table>"])
    lines.extend(["</body>", "</html>", ""])
    return "\n".join(lines)


__all__ = [
    "LinkIssue",
    "LinkResult",
    "MarkdownLinkTarget",
    "parse_markdown_links",
    "render_html",
    "render_json",
    "render_markdown",
    "render_terminal",
    "scan_links",
]
