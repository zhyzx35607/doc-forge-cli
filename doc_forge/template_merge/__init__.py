"""从 CSV 和 Markdown 模板批量生成个性化离线文档。"""

from __future__ import annotations

import csv
import html
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from doc_forge.render import _make_markdown, _set_heading_ids

_PLACEHOLDER = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
_MARKDOWN_PUNCTUATION = re.compile(r"([\\`*_{}\[\]#+\-.!])")
_UNSAFE_FILENAME = re.compile(r'[\x00-\x1f<>:"/\\|?*]')
_PAGE_STYLE = """body{max-width:48rem;margin:3rem auto;padding:0 1.25rem;color:#20242b;font:16px/1.7 system-ui,sans-serif}h1,h2,h3{line-height:1.3}a{color:#1459a6}pre{overflow:auto;padding:1rem;background:#f2f4f7}code{font-family:ui-monospace,monospace}.doc-links{display:flex;gap:1rem;margin:1rem 0 2rem}.doc-links a{font-size:.9rem}li{margin:.5rem 0}"""


@dataclass(frozen=True)
class MergeRow:
    """CSV 中的一条数据记录及其物理起始行号。"""

    number: int
    line_number: int
    values: dict[str, str]


@dataclass(frozen=True)
class MergePlan:
    """模板、数据行及生成前检查结果。"""

    template_path: Path
    csv_path: Path
    output: Path
    template: str
    headers: tuple[str, ...]
    rows: tuple[MergeRow, ...]
    fields: tuple[str, ...]
    name_field: str | None
    missing_fields: tuple[str, ...]
    missing_rows: dict[str, tuple[int, ...]]
    conflicts: dict[str, tuple[int, ...]]
    occupied_paths: tuple[str, ...]
    source_conflicts: tuple[str, ...]

    @property
    def ready(self) -> bool:
        return not (
            self.missing_fields
            or self.missing_rows
            or self.conflicts
            or self.occupied_paths
            or self.source_conflicts
        )


class _TrackedLines:
    """记录 csv.reader 为当前记录消费的物理行。"""

    def __init__(self, lines: list[str]) -> None:
        self.lines = iter(lines)
        self.line_number = 0
        self.current_record: list[tuple[int, str]] = []

    def __iter__(self) -> _TrackedLines:
        return self

    def __next__(self) -> str:
        line = next(self.lines)
        self.line_number += 1
        self.current_record.append((self.line_number, line))
        return line

    def record_start(self) -> int:
        start = next((number for number, line in self.current_record if line.strip()), self.line_number)
        self.current_record.clear()
        return start


def read_csv(csv_path: Path) -> tuple[tuple[str, ...], tuple[MergeRow, ...]]:
    """读取 UTF-8 CSV，兼容 BOM、引号和跨物理行字段。"""

    csv_path = Path(csv_path)
    with csv_path.open(encoding="utf-8-sig", newline="") as csv_file:
        lines = csv_file.readlines()
    tracked = _TrackedLines(lines)
    reader = csv.reader(tracked, strict=True)
    try:
        for headers in reader:
            tracked.record_start()
            if headers:
                break
        else:
            raise StopIteration
    except StopIteration as error:
        raise ValueError("CSV 文件为空，必须包含表头和至少一条数据记录") from error
    except csv.Error as error:
        raise ValueError(f"CSV 表头格式错误：{error}") from error

    tracked.record_start()
    headers = tuple(headers)
    if not headers or any(not header for header in headers):
        raise ValueError("CSV 表头不能为空")
    if len(set(headers)) != len(headers):
        raise ValueError("CSV 表头包含重名字段")

    rows: list[MergeRow] = []
    try:
        for values in reader:
            line_number = tracked.record_start()
            if not values:
                continue
            number = len(rows) + 1
            if len(values) > len(headers):
                raise ValueError(f"CSV 第 {line_number} 行的字段数多于表头")
            padded = values + [""] * (len(headers) - len(values))
            rows.append(MergeRow(number, line_number, dict(zip(headers, padded, strict=True))))
    except csv.Error as error:
        raise ValueError(f"CSV 第 {tracked.line_number} 行格式错误：{error}") from error
    if not rows:
        raise ValueError("CSV 至少需要一条数据记录")
    return headers, tuple(rows)


def _filename_stem(value: str, fallback: str) -> str:
    stem = _UNSAFE_FILENAME.sub("_", value).strip(" .")
    stem = re.sub(r"\s+", " ", stem)
    return stem[:120] or fallback


def _markdown_text(value: str) -> str:
    escaped = html.escape(value, quote=True)
    escaped = _MARKDOWN_PUNCTUATION.sub(r"\\\1", escaped)
    return escaped.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "  \n")


def _render_markdown(template: str, values: dict[str, str]) -> str:
    return _PLACEHOLDER.sub(
        lambda match: _markdown_text(values.get(match.group(1).strip(), "")),
        template,
    )


def _document_names(rows: tuple[MergeRow, ...], name_field: str | None) -> list[tuple[MergeRow, str]]:
    width = len(str(len(rows)))
    documents = []
    for row in rows:
        raw_name = row.values.get(name_field, "") if name_field else str(row.number).zfill(width)
        documents.append((row, _filename_stem(raw_name, f"第{row.number}行")))
    return documents


def prepare_merge(
    template: Path,
    csv_path: Path,
    output: Path,
    name_field: str | None = None,
) -> MergePlan:
    """读取输入并计算缺失字段、文件名冲突及已占用路径。"""

    template_path = Path(template).resolve()
    csv_path = Path(csv_path).resolve()
    output_path = Path(output).resolve()
    if not template_path.is_file():
        raise ValueError(f"模板文件不存在：{template_path}")
    if output_path.exists() and not output_path.is_dir():
        raise ValueError(f"输出位置必须是文件夹：{output_path}")

    template_text = template_path.read_text(encoding="utf-8-sig")
    headers, rows = read_csv(csv_path)
    fields = tuple(dict.fromkeys(match.group(1).strip() for match in _PLACEHOLDER.finditer(template_text)))
    required_fields = tuple(dict.fromkeys((*fields, *((name_field,) if name_field else ()))))
    missing_fields = tuple(field for field in required_fields if field not in headers)
    missing_rows = {
        field: tuple(row.line_number for row in rows if not row.values.get(field, "").strip())
        for field in required_fields
        if field in headers and any(not row.values.get(field, "").strip() for row in rows)
    }
    if any(field in missing_fields for field in required_fields):
        for field in required_fields:
            if field in missing_fields:
                missing_rows[field] = tuple(row.line_number for row in rows)

    documents = _document_names(rows, name_field)
    seen: dict[str, tuple[str, list[int]]] = {}
    for row, stem in documents:
        for suffix in ("md", "html"):
            filename = f"{stem}.{suffix}"
            key = unicodedata.normalize("NFC", filename).casefold()
            if key not in seen:
                seen[key] = (filename, [])
            seen[key][1].append(row.line_number)
    conflicts: dict[str, tuple[int, ...]] = {}
    for filename, line_numbers in seen.values():
        if len(line_numbers) > 1:
            conflicts[filename] = tuple(line_numbers)
    index_key = unicodedata.normalize("NFC", "index.html").casefold()
    if index_key in seen:
        filename, line_numbers = seen[index_key]
        conflicts[filename] = tuple(line_numbers)

    output_names = [f"{stem}.{suffix}" for _, stem in documents for suffix in ("md", "html")]
    output_names.append("index.html")
    occupied_paths = tuple(
        dict.fromkeys(name for name in output_names if (output_path / name).exists())
    )
    source_paths = {template_path, csv_path}
    source_conflicts = tuple(
        dict.fromkeys(name for name in output_names if (output_path / name).resolve() in source_paths)
    )
    return MergePlan(
        template_path=template_path,
        csv_path=csv_path,
        output=output_path,
        template=template_text,
        headers=headers,
        rows=rows,
        fields=fields,
        name_field=name_field,
        missing_fields=missing_fields,
        missing_rows=missing_rows,
        conflicts=conflicts,
        occupied_paths=occupied_paths,
        source_conflicts=source_conflicts,
    )


def render_preview(plan: MergePlan, row_number: int) -> str:
    """返回指定数据记录的 Markdown 预览，不创建或写入文件。"""

    row = next((row for row in plan.rows if row.number == row_number), None)
    if row is None:
        raise ValueError(f"CSV 数据行号不存在：{row_number}")
    return _render_markdown(plan.template, row.values)


def _render_html(
    template: str,
    values: dict[str, str],
    title: str,
) -> str:
    markdown = _render_markdown(template, values)
    renderer = _make_markdown("zh")
    tokens = renderer.parse(markdown)
    _set_heading_ids(tokens)
    body = renderer.renderer.render(tokens, renderer.options, {})
    links = (
        '<nav class="doc-links"><a href="index.html">返回索引</a> '
        '<a href="' + quote(title + ".md", safe="-._~") + '">下载 Markdown</a></nav>'
    )
    return f'''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <style>{_PAGE_STYLE}</style>
</head>
<body>
  {links}
  <main>{body}</main>
</body>
</html>
'''


def _render_index(documents: list[tuple[MergeRow, str]]) -> str:
    items = "".join(
        '<li><a href="' + quote(stem + ".html", safe="-._~") + '">' + html.escape(stem)
        + '</a> <a href="' + quote(stem + ".md", safe="-._~") + '">Markdown</a></li>'
        for _, stem in documents
    )
    return f'''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>批量生成文档</title>
  <style>{_PAGE_STYLE}</style>
</head>
<body>
  <main><h1>批量生成文档</h1><ul>{items}</ul></main>
</body>
</html>
'''


def generate_merge(plan: MergePlan) -> int:
    """写入每行对应的 Markdown、独立 HTML 和离线索引页。"""

    if not plan.ready:
        raise ValueError("合并计划存在预检问题，请先修复缺失字段或文件名冲突")

    documents = _document_names(plan.rows, plan.name_field)
    rendered: list[tuple[str, str]] = []
    for row, stem in documents:
        markdown = _render_markdown(plan.template, row.values)
        rendered.append((stem + ".md", markdown))
        rendered.append((stem + ".html", _render_html(plan.template, row.values, stem)))
    rendered.append(("index.html", _render_index(documents)))

    plan.output.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []
    try:
        for filename, content in rendered:
            destination = plan.output / filename
            with destination.open("x", encoding="utf-8", newline="\n") as output_file:
                created.append(destination)
                output_file.write(content)
    except OSError:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise
    return len(plan.rows)


__all__ = [
    "MergePlan",
    "MergeRow",
    "generate_merge",
    "prepare_merge",
    "read_csv",
    "render_preview",
]
