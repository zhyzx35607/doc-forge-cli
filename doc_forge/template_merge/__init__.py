"""Batch-merge a UTF-8 CSV into simple Markdown documents."""

from __future__ import annotations

import csv
import html
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from markdown_it import MarkdownIt

_PLACEHOLDER = re.compile(r"\{\{([^{}]+)\}\}")
_MARKDOWN_PUNCTUATION = set(r"\\\`*_{}[]<>()#+-.!|~$%&=:@^;,'\"/?")


@dataclass
class MergePlan:
    """Validated source data and the filenames a merge would create."""

    csv_path: Path
    template_path: Path
    template_text: str
    headers: list[str]
    rows: list[dict[str, str]]
    row_numbers: list[int]
    output_names: list[str]
    missing_fields: list[str]
    missing_field_lines: dict[str, list[int]]
    duplicate_names: dict[str, list[int]]
    name_field: str | None


def _markdown_text(value: str) -> str:
    """Escape CSV values so they render as text, while keeping their line breaks."""
    escaped = "".join("\\" + char if char in _MARKDOWN_PUNCTUATION else char for char in value)
    return escaped.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "  \n")


def _code_ranges(template: str) -> list[tuple[int, int]]:
    """Find fenced and inline code regions so inserted text keeps its context."""
    ranges: list[tuple[int, int]] = []
    fenced_ranges: list[tuple[int, int]] = []
    fence: tuple[str, int, int] | None = None
    offset = 0
    for line in template.splitlines(keepends=True):
        match = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if fence is None and match:
            marker = match.group(1)
            fence = (marker[0], len(marker), offset)
        elif fence is not None:
            character, length, start = fence
            closing = re.match(rf" {{0,3}}{re.escape(character)}{{{length},}}[ \t]*(?:\r?\n)?$", line)
            if closing:
                end = offset + len(line)
                fenced_ranges.append((start, end))
                ranges.append((start, end))
                fence = None
        offset += len(line)
    if fence is not None:
        unclosed_range = (fence[2], len(template))
        fenced_ranges.append(unclosed_range)
        ranges.append(unclosed_range)

    excluded = sorted(fenced_ranges)
    tick_runs = list(re.finditer(r"(?<!`)`+(?!`)", template))
    index = 0
    while index < len(tick_runs):
        opening = tick_runs[index]
        if any(start <= opening.start() < end for start, end in excluded):
            index += 1
            continue
        closing_index = next(
            (
                candidate
                for candidate in range(index + 1, len(tick_runs))
                if tick_runs[candidate].group() == opening.group()
                and not any(start <= tick_runs[candidate].start() < end for start, end in excluded)
            ),
            None,
        )
        if closing_index is None:
            index += 1
            continue
        closing = tick_runs[closing_index]
        ranges.append((opening.start(), closing.end()))
        index = closing_index + 1
    return sorted(ranges)


def _render_row(template: str, row: dict[str, str]) -> str:
    # A single substitution pass means a CSV value containing {{...}} stays literal.
    code_ranges = _code_ranges(template)

    def replacement(match: re.Match[str]) -> str:
        value = row.get(match.group(1).strip(), "")
        if any(start <= match.start() < end for start, end in code_ranges):
            return value.replace("\r\n", "\n").replace("\r", "\n")
        return _markdown_text(value)

    return _PLACEHOLDER.sub(
        replacement, template
    )


def _filename_segment(value: str, row_number: int) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip()
    # Keep readable Chinese and letters, but collapse path separators and punctuation.
    segment = re.sub(r"[^\w.-]+", "-", normalized, flags=re.UNICODE).strip(" .-")
    # Reserve room for the prefix and extension within common 255-byte limits.
    segment = segment[:80].encode("utf-8")[:240].decode("utf-8", errors="ignore")
    segment = segment.rstrip(" .-")
    if not segment or segment in {".", ".."}:
        segment = f"第{row_number}行"
    if segment.split(".", 1)[0].upper() in {
        "CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }:
        segment = f"_{segment}"
    return segment


def prepare_merge(
    csv_path: Path, template_path: Path, name_field: str | None
) -> MergePlan:
    """Read and validate a CSV/template pair without writing any files."""
    csv_path = Path(csv_path).resolve()
    template_path = Path(template_path).resolve()
    if not csv_path.is_file():
        raise ValueError(f"CSV 文件不存在：{csv_path}")
    if not template_path.is_file():
        raise ValueError(f"模板文件不存在：{template_path}")

    try:
        template_text = template_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"模板必须使用 UTF-8 编码：{template_path}") from error

    rows: list[dict[str, str]] = []
    row_numbers: list[int] = []
    try:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as source:
            reader = csv.reader(source, strict=True)
            try:
                headers = next(reader)
            except StopIteration as error:
                raise ValueError(f"CSV 文件为空：{csv_path}") from error
            headers = [header.strip() for header in headers]
            if not headers or any(not header for header in headers):
                raise ValueError("CSV 表头不能包含空字段名")
            if len(set(headers)) != len(headers):
                raise ValueError("CSV 表头包含重名字段")

            previous_line = reader.line_num
            for values in reader:
                start_line = previous_line + 1
                previous_line = reader.line_num
                if not values:
                    continue
                if len(values) != len(headers):
                    raise ValueError(
                        f"CSV 第 {start_line} 行字段数为 {len(values)}，与表头的 {len(headers)} 列不符"
                    )
                rows.append(dict(zip(headers, values, strict=True)))
                row_numbers.append(start_line)
    except UnicodeDecodeError as error:
        raise ValueError(f"CSV 必须使用 UTF-8 编码：{csv_path}") from error
    except csv.Error as error:
        raise ValueError(f"CSV 第 {reader.line_num} 行附近格式错误：{error}") from error

    if not rows:
        raise ValueError("CSV 中没有可生成的名单行")
    if name_field is not None and name_field not in headers:
        raise ValueError(f"用于命名的字段不在 CSV 表头中：{name_field}")

    template_fields = {match.group(1).strip() for match in _PLACEHOLDER.finditer(template_text)}
    missing_fields = sorted(template_fields - set(headers))
    missing_field_lines: dict[str, list[int]] = {field: [] for field in missing_fields}
    for match in _PLACEHOLDER.finditer(template_text):
        field = match.group(1).strip()
        if field in missing_field_lines:
            line_number = template_text.count("\n", 0, match.start()) + 1
            missing_field_lines[field].append(line_number)

    output_names: list[str] = []
    name_rows: dict[str, tuple[str, list[int]]] = {}
    for row, row_number in zip(rows, row_numbers, strict=True):
        value = row[name_field] if name_field else f"第{row_number}行"
        segment = _filename_segment(value, row_number)
        # Prefixing the document files reserves index.html for the clickable index.
        output_name = f"doc-{segment}"
        output_names.append(output_name)
        collision_key = unicodedata.normalize("NFKC", output_name).casefold()
        if collision_key not in name_rows:
            name_rows[collision_key] = (output_name, [])
        name_rows[collision_key][1].append(row_number)
    duplicate_names = {
        name: lines for name, lines in name_rows.values() if len(lines) > 1
    }

    return MergePlan(
        csv_path=csv_path,
        template_path=template_path,
        template_text=template_text,
        headers=headers,
        rows=rows,
        row_numbers=row_numbers,
        output_names=output_names,
        missing_fields=missing_fields,
        missing_field_lines=missing_field_lines,
        duplicate_names=duplicate_names,
        name_field=name_field,
    )


def _row_for_line(plan: MergePlan, row_number: int) -> dict[str, str]:
    try:
        index = plan.row_numbers.index(row_number)
    except ValueError as error:
        raise ValueError(f"CSV 中没有第 {row_number} 行记录") from error
    return plan.rows[index]


def render_preview(plan: MergePlan, row_number: int) -> str:
    """Render one CSV record, selected by its physical starting line number."""
    return _render_row(plan.template_text, _row_for_line(plan, row_number))


def _html_document(title: str, markdown: str) -> str:
    body = MarkdownIt(
        "default", {"html": False, "linkify": False, "typographer": False}
    ).render(markdown)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
:root {{ color-scheme: light; font-family: system-ui, -apple-system, "Noto Sans CJK SC", sans-serif; color: #243044; background: #f3f5f8; }}
body {{ margin: 0; padding: 2rem 1rem; }}
main {{ max-width: 48rem; margin: auto; padding: 2rem; background: white; border-radius: .75rem; box-shadow: 0 1rem 3rem #17203318; line-height: 1.75; overflow-wrap: anywhere; }}
h1, h2, h3 {{ line-height: 1.3; }}
pre {{ padding: 1rem; overflow: auto; background: #f3f5f8; border-radius: .4rem; }}
blockquote {{ margin-left: 0; padding-left: 1rem; border-left: .25rem solid #93a4bb; color: #526078; }}
table {{ border-collapse: collapse; }}
th, td {{ border: 1px solid #d7deea; padding: .4rem .65rem; }}
</style>
</head>
<body><main>{body}</main></body>
</html>
"""


def generate_documents(plan: MergePlan, output: Path) -> Path:
    """Write Markdown, standalone HTML, and a Chinese HTML index."""
    if plan.missing_fields:
        raise ValueError("模板引用了 CSV 中不存在的字段：" + "、".join(plan.missing_fields))
    if plan.duplicate_names:
        details = "；".join(
            f"{name}（第 {', '.join(map(str, lines))} 行）"
            for name, lines in sorted(plan.duplicate_names.items())
        )
        raise ValueError(f"生成文件名重复：{details}")

    output = Path(output).resolve()
    if output.exists() and not output.is_dir():
        raise ValueError(f"输出路径不是文件夹：{output}")

    rendered = [render_preview(plan, row_number) for row_number in plan.row_numbers]
    targets = [
        target
        for name in plan.output_names
        for target in (output / f"{name}.md", output / f"{name}.html")
    ]
    targets.append(output / "index.html")
    input_paths = {plan.csv_path.resolve(), plan.template_path.resolve()}
    for target in targets:
        if target.resolve() in input_paths:
            raise ValueError(f"输出文件会覆盖输入文件，已停止：{target}")
        if target.exists() and any(target.samefile(source) for source in input_paths):
            raise ValueError(f"输出文件与输入文件指向同一文件，已停止：{target}")
        if target.is_symlink():
            raise ValueError(f"输出文件是符号链接，为避免写入其他位置已停止：{target}")
        if target.exists() and not target.is_file():
            raise ValueError(f"输出文件路径被目录或其他文件类型占用，已停止：{target}")

    output.mkdir(parents=True, exist_ok=True)
    entries: list[tuple[int, str, str]] = []
    for name, row_number, row, markdown in zip(
        plan.output_names, plan.row_numbers, plan.rows, rendered, strict=True
    ):
        markdown_path = output / f"{name}.md"
        html_path = output / f"{name}.html"
        markdown_path.write_text(markdown, encoding="utf-8")
        html_path.write_text(_html_document(name, markdown), encoding="utf-8")
        label = row[plan.name_field].strip() if plan.name_field else ""
        entries.append((row_number, name, label or f"第 {row_number} 行"))

    links = "\n".join(
        f'<li>CSV 第 {row_number} 行：<a href="{quote(name + ".html", safe="")}">{html.escape(label)}（HTML）</a>'
        f' · <a href="{quote(name + ".md", safe="")}">Markdown</a></li>'
        for row_number, name, label in entries
    )
    index = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>批量文档索引</title>
<style>
body {{ max-width: 56rem; margin: 3rem auto; padding: 0 1rem; font: 1rem/1.7 system-ui, -apple-system, "Noto Sans CJK SC", sans-serif; color: #243044; }}
li {{ margin: .55rem 0; }}
a {{ color: #145dbf; }}
</style>
</head>
<body><main><h1>批量生成文档索引</h1><p>共生成 {len(entries)} 份文档。选择 HTML 可离线阅读，也可下载 Markdown 文件。</p><ol>{links}</ol></main></body>
</html>
"""
    index_path = output / "index.html"
    index_path.write_text(index, encoding="utf-8")
    return index_path


__all__ = ["MergePlan", "prepare_merge", "render_preview", "generate_documents"]
