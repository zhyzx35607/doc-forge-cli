"""Find broken links in a directory of Markdown documents."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from html import escape, unescape
import json
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from markdown_it import MarkdownIt


@dataclass(frozen=True)
class LinkIssue:
    """A broken link and its location in a Markdown document."""

    path: str
    line: int
    url: str
    reason: str


@dataclass(frozen=True)
class MarkdownLinkTarget:
    """A parsed link target and its exact half-open source span."""

    url: str
    start: int
    end: int
    line: int


def _link_targets(token: object) -> list[str]:
    targets: list[str] = []
    for child in getattr(token, "children", None) or []:
        if child.type == "link_open":
            target = child.attrGet("href")
        elif child.type == "image":
            target = child.attrGet("src")
        else:
            continue
        if target:
            targets.append(target)
    return targets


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
    closing = text.find(run, run_end, end)
    return run_end if closing < 0 else closing + len(run)


def _closing_bracket(text: str, opening: int, end: int) -> int | None:
    depth = 0
    index = opening
    while index < end:
        if text[index] == "`":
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


def _inline_destination(
    text: str, opening: int, end: int
) -> tuple[int, int, int] | None:
    """Return destination span and closing-paren offset for ``(...)`` links."""
    if opening >= end or text[opening] != "(":
        return None
    index = _skip_space(text, opening + 1, end)
    if index >= end:
        return None

    if text[index] == "<":
        start = index + 1
        index = start
        while index < end:
            if text[index] == ">" and not _is_escaped(text, index):
                target_end = index
                index += 1
                break
            if text[index] in "\r\n":
                return None
            index += 1
        else:
            return None
    else:
        start = index
        nesting = 0
        while index < end:
            char = text[index]
            if _is_escaped(text, index):
                index += 1
            elif char in " \t\r\n" and nesting == 0:
                break
            elif char == "(":
                nesting += 1
            elif char == ")":
                if nesting == 0:
                    break
                nesting -= 1
            index += 1
        target_end = index

    index = _skip_space(text, index, end)
    if index < end and text[index] != ")":
        title_start = index
        if text[index] in "\"'":
            quote = text[index]
            index += 1
            while index < end:
                if text[index] == quote and not _is_escaped(text, index):
                    index += 1
                    break
                index += 1
        elif text[index] == "(":
            index += 1
            depth = 1
            while index < end and depth:
                if not _is_escaped(text, index):
                    if text[index] == "(":
                        depth += 1
                    elif text[index] == ")":
                        depth -= 1
                index += 1
        else:
            return None
        if index == title_start or index > end:
            return None
        index = _skip_space(text, index, end)

    if index >= end or text[index] != ")":
        return None
    return start, target_end, index


def _reference_key(label: str) -> str:
    label = unescape(label)
    label = re.sub(r"\\([!\"#$%&'()*+,\-./:;<=>?@\[\\\]^_`{|}~])", r"\1", label)
    return " ".join(label.split()).upper()


def _reference_destinations(
    text: str, references: dict[str, object], excluded_lines: set[int]
) -> dict[str, tuple[int, int]]:
    normalized_references = {_reference_key(key): value for key, value in references.items()}
    found: dict[str, tuple[int, int]] = {}
    line_start = 0
    for line_number, line in enumerate(text.splitlines(keepends=True)):
        if line_number not in excluded_lines:
            prefix_length = len(line) - len(line.lstrip(" "))
            if prefix_length <= 3 and prefix_length < len(line) and line[prefix_length] == "[":
                line_end = len(line.rstrip("\r\n"))
                closing = _closing_bracket(line, prefix_length, line_end)
                if closing is not None and closing + 1 < line_end and line[closing + 1] == ":":
                    key = _reference_key(line[prefix_length + 1 : closing])
                    index = _skip_space(line, closing + 2, line_end)
                    if key in normalized_references and key not in found and index < line_end:
                        if line[index] == "<":
                            target_start = index + 1
                            target_end = line.find(">", target_start, line_end)
                        else:
                            target_start = index
                            nesting = 0
                            while index < line_end:
                                if _is_escaped(line, index):
                                    index += 1
                                elif line[index] in " \t":
                                    break
                                elif line[index] == "(":
                                    nesting += 1
                                    index += 1
                                elif line[index] == ")" and nesting:
                                    nesting -= 1
                                    index += 1
                                else:
                                    index += 1
                            target_end = index
                        if target_end is not None and target_end >= target_start:
                            found[key] = (line_start + target_start, line_start + target_end)
        line_start += len(line)
    return found


def parse_markdown_links(text: str) -> list[MarkdownLinkTarget]:
    """Parse links and images, retaining the source span of each destination.

    Offsets are Python string offsets and ``end`` is exclusive. For reference
    links the span points to the destination in the reference definition, so
    repeated uses intentionally share a span. Code blocks and code spans are
    ignored by MarkdownIt before source locations are resolved.
    """
    parser = MarkdownIt()
    environment: dict[str, object] = {}
    tokens = parser.parse(text, environment)
    references = environment.get("references", {})
    if not isinstance(references, dict):
        references = {}

    expected: Counter[str] = Counter()
    for token in tokens:
        if token.type == "inline":
            expected.update(_link_targets(token))

    code_lines = {
        line
        for token in tokens
        if token.type in {"fence", "code_block"} and token.map
        for line in range(token.map[0], token.map[1])
    }
    definition_spans = _reference_destinations(text, references, code_lines)
    line_starts = [0]
    line_starts.extend(index + 1 for index, char in enumerate(text) if char == "\n")
    found: list[MarkdownLinkTarget] = []

    def add_candidate(snippet: str, target_span: tuple[int, int]) -> None:
        parsed = parser.parseInline(snippet, {"references": references})
        targets = _link_targets(parsed[0]) if parsed else []
        for target in targets:
            if expected[target] <= 0:
                continue
            expected[target] -= 1
            start, end = target_span
            line = text.count("\n", 0, start) + 1
            found.append(MarkdownLinkTarget(target, start, end, line))

    for token in tokens:
        if token.type != "inline" or not token.map:
            continue
        start = line_starts[token.map[0]]
        end = line_starts[token.map[1]] if token.map[1] < len(line_starts) else len(text)
        index = start
        while index < end:
            if text[index] == "`":
                index = _skip_code_span(text, index, end)
                continue
            if text[index] == "<" and not _is_escaped(text, index):
                close = text.find(">", index + 1, end)
                if close >= 0:
                    add_candidate(text[index : close + 1], (index + 1, close))
                    index = close + 1
                    continue

            image = text[index] == "!" and index + 1 < end and text[index + 1] == "["
            opening = index + 1 if image else index
            image_label = opening == index and index > start and text[index - 1] == "!"
            if text[opening] == "[" and not image_label and not _is_escaped(text, opening):
                closing = _closing_bracket(text, opening, end)
                if closing is not None:
                    after = closing + 1
                    link_open = _skip_space(text, after, end)
                    if link_open < end and text[link_open] == "(":
                        destination = _inline_destination(text, link_open, end)
                        if destination is not None:
                            target_start, target_end, link_end = destination
                            snippet_start = index if image else opening
                            add_candidate(text[snippet_start : link_end + 1], (target_start, target_end))
                    else:
                        reference_end = after
                        label = text[opening + 1 : closing]
                        reference_key = _reference_key(label)
                        if after < end and text[after] == "[":
                            reference_close = _closing_bracket(text, after, end)
                            if reference_close is not None:
                                explicit_label = text[after + 1 : reference_close]
                                reference_key = _reference_key(explicit_label or label)
                                reference_end = reference_close + 1
                        if reference_key in definition_spans:
                            snippet_start = index if image else opening
                            add_candidate(
                                text[snippet_start:reference_end],
                                definition_spans[reference_key],
                            )
            index += 1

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


def _target_issue(
    url: str,
    source: Path,
    root: Path,
    check_web: bool,
    check_anchors: bool,
    timeout: float,
    web_cache: dict[str, str | None],
    anchor_cache: dict[Path, set[str]],
) -> str | None:
    try:
        parsed = urlsplit(url)
    except ValueError:
        return "链接格式无效"

    scheme = parsed.scheme.lower()
    if scheme in {"http", "https"}:
        if not check_web:
            return None
        if url not in web_cache:
            web_cache[url] = _web_issue(url, timeout)
        return web_cache[url]
    if not scheme and parsed.netloc:
        if not check_web:
            return None
        web_url = urlunsplit(("https", parsed.netloc, parsed.path, parsed.query, parsed.fragment))
        if web_url not in web_cache:
            web_cache[web_url] = _web_issue(web_url, timeout)
        return web_cache[web_url]
    if scheme:
        return None

    if not parsed.path:
        if check_anchors and parsed.fragment:
            return _anchor_issue(source, parsed.fragment, anchor_cache)
        return None
    relative_path = Path(unquote(parsed.path).lstrip("/"))
    target = (root / relative_path) if parsed.path.startswith("/") else (source.parent / relative_path)
    if not target.exists():
        return "目标文件不存在"
    if check_anchors and parsed.fragment and target.suffix.lower() == ".md":
        return _anchor_issue(target, parsed.fragment, anchor_cache)
    return None


def _heading_anchors(path: Path) -> set[str]:
    from doc_forge.render import _make_markdown, _set_heading_ids

    markdown = _make_markdown("zh")
    tokens = markdown.parse(path.read_text(encoding="utf-8"))
    return _set_heading_ids(tokens)[1]


def _anchor_issue(target: Path, fragment: str, anchor_cache: dict[Path, set[str]]) -> str | None:
    if target not in anchor_cache:
        anchor_cache[target] = _heading_anchors(target)
    if unquote(fragment) not in anchor_cache[target]:
        return "标题锚点不存在"
    return None


def _line_links(text: str, references: dict[str, object]) -> list[str]:
    tokens = MarkdownIt().parseInline(text, {"references": references})
    return _link_targets(tokens[0]) if tokens else []


def _scan_document(
    source: Path,
    relative_path: str,
    root: Path,
    check_web: bool,
    check_anchors: bool,
    timeout: float,
    web_cache: dict[str, str | None],
    anchor_cache: dict[Path, set[str]],
) -> list[LinkIssue]:
    text = source.read_text(encoding="utf-8")
    markdown = MarkdownIt()
    environment: dict[str, object] = {}
    tokens = markdown.parse(text, environment)
    issues: list[LinkIssue] = []

    for token in tokens:
        if token.type != "inline" or not token.map:
            continue

        all_targets = Counter(_link_targets(token))
        start_line = token.map[0]
        lines = token.content.splitlines()
        for offset, line in enumerate(lines):
            line_number = start_line + offset + 1
            line_targets = _line_links(line, environment.get("references", {}))
            for target in line_targets:
                if all_targets[target] == 0:
                    continue
                all_targets[target] -= 1
                reason = _target_issue(
                    target, source, root, check_web, check_anchors, timeout, web_cache, anchor_cache
                )
                if reason:
                    issues.append(LinkIssue(relative_path, line_number, target, reason))

        for target, remaining in all_targets.items():
            if not remaining:
                continue
            occurrence_line = start_line + 1
            for offset, line in enumerate(lines):
                if target in line:
                    occurrence_line = start_line + offset + 1
                    break
            reason = _target_issue(
                target, source, root, check_web, check_anchors, timeout, web_cache, anchor_cache
            )
            if reason:
                issues.extend(
                    LinkIssue(relative_path, occurrence_line, target, reason) for _ in range(remaining)
                )

    return issues


def scan_links(
    root: Path,
    check_web: bool = True,
    timeout: float = 5.0,
    check_anchors: bool = True,
) -> list[LinkIssue]:
    """Scan Markdown files for broken relative links, heading anchors, and HTTP(S) links."""
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"扫描目录不存在：{root}")

    files = sorted(
        (path for path in root.rglob("*") if path.is_file() and path.suffix.lower() == ".md"),
        key=lambda path: path.relative_to(root).as_posix().casefold(),
    )
    web_cache: dict[str, str | None] = {}
    anchor_cache: dict[Path, set[str]] = {}
    issues = [
        issue
        for source in files
        for issue in _scan_document(
            source,
            source.relative_to(root).as_posix(),
            root,
            check_web,
            check_anchors,
            timeout,
            web_cache,
            anchor_cache,
        )
    ]
    return sorted(issues, key=lambda issue: (issue.path.casefold(), issue.line, issue.url))


def render_terminal(issues: Sequence[LinkIssue]) -> str:
    """Render a concise Simplified Chinese terminal result."""
    if not issues:
        return "链接检查完成，未发现失效链接。"

    lines = [f"链接检查完成，发现 {len(issues)} 个失效链接。"]
    for issue in issues:
        lines.append(f"{issue.path}:{issue.line}  {issue.url}  {issue.reason}")
    return "\n".join(lines)


def render_markdown(issues: Sequence[LinkIssue]) -> str:
    """Render a Simplified Chinese Markdown report."""
    lines = ["# Markdown 链接检查报告", "", f"检查结果：发现 {len(issues)} 个失效链接。", ""]
    if not issues:
        lines.extend(["未发现失效链接。", ""])
        return "\n".join(lines)

    lines.extend(["| 文件 | 行号 | 链接 | 原因 |", "| --- | ---: | --- | --- |"])
    for issue in issues:
        path = issue.path.replace("|", "\\|").replace("\n", " ")
        url = issue.url.replace("|", "\\|").replace("\n", " ")
        reason = issue.reason.replace("|", "\\|").replace("\n", " ")
        lines.append(f"| `{path}` | {issue.line} | `{url}` | {reason} |")
    lines.append("")
    return "\n".join(lines)


def render_json(issues: Sequence[LinkIssue]) -> str:
    """Render a UTF-8-friendly JSON array of link issues."""
    records = [
        {"path": issue.path, "line": issue.line, "url": issue.url, "reason": issue.reason}
        for issue in issues
    ]
    return json.dumps(records, ensure_ascii=False, indent=2) + "\n"


def render_html(issues: Sequence[LinkIssue]) -> str:
    """Render a self-contained Simplified Chinese HTML report."""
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
        f"  <p>检查结果：发现 {len(issues)} 个失效链接。</p>",
    ]
    if not issues:
        lines.append("  <p>未发现失效链接。</p>")
    else:
        lines.extend(
            [
                "  <table>",
                "    <thead><tr><th>文件</th><th>行号</th><th>链接</th><th>原因</th></tr></thead>",
                "    <tbody>",
            ]
        )
        for issue in issues:
            lines.append(
                "      <tr>"
                f"<td><code>{escape(issue.path, quote=True)}</code></td>"
                f"<td>{escape(str(issue.line), quote=True)}</td>"
                f"<td><code>{escape(issue.url, quote=True)}</code></td>"
                f"<td>{escape(issue.reason, quote=True)}</td>"
                "</tr>"
            )
        lines.extend(["    </tbody>", "  </table>"])
    lines.extend(["</body>", "</html>", ""])
    return "\n".join(lines)


__all__ = [
    "LinkIssue",
    "MarkdownLinkTarget",
    "parse_markdown_links",
    "render_html",
    "render_json",
    "render_markdown",
    "render_terminal",
    "scan_links",
]
