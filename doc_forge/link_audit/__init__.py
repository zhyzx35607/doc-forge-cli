"""Find broken links in a directory of Markdown documents."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from html import escape
import json
from pathlib import Path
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


__all__ = ["LinkIssue", "render_html", "render_json", "render_markdown", "render_terminal", "scan_links"]
