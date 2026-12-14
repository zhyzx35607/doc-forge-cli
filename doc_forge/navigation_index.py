"""Build a Markdown navigation page from a directory of documents."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
from urllib.parse import quote

from doc_forge.render import (
    MARKDOWN_SUFFIXES,
    _inline_text,
    _make_markdown,
    _set_heading_ids,
)

_GENERATED_MARKER = "<!-- doc-forge:navigation-index -->"


def _read_document(
    path: Path, source: Path, parser, warnings: list[str]
) -> tuple[str, list[tuple[int, str, str]]]:
    try:
        markdown = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(f"Markdown 文档不是有效的 UTF-8 文件：{path}") from error

    tokens = parser.parse(markdown)
    _set_heading_ids(tokens)
    parsed_headings: list[tuple[int, int, str, str]] = []
    title = ""
    duplicate_lines: dict[str, list[int]] = {}
    for index, token in enumerate(tokens):
        if token.type != "heading_open" or index + 1 >= len(tokens):
            continue
        inline = tokens[index + 1]
        if inline.type != "inline":
            continue
        text = _inline_text(inline).strip()
        line = token.map[0] + 1 if token.map else 1
        if text:
            duplicate_lines.setdefault(text, []).append(line)
            if token.tag == "h1" and not title:
                title = text
            anchor = token.meta["slug"]
            if token.tag != "h1":
                parsed_headings.append((index, int(token.tag[1]), text, anchor))

    relative = path.relative_to(source).as_posix()
    if not title:
        title = path.relative_to(source).stem
        warnings.append(f"{relative}:1: 未找到一级标题，已使用文件名作为页面标题")

    for text, lines in duplicate_lines.items():
        if len(lines) > 1:
            others = ", ".join(str(line) for line in lines[1:])
            warnings.append(
                f"{relative}:{lines[0]}: 重复标题 {text!r}（另见第 {others} 行）"
            )

    headings = [(level, text, anchor) for _, level, text, anchor in parsed_headings]
    return title, headings


def _discover_markdown(source: Path, output: Path) -> list[Path]:
    files = [
        path
        for path in source.rglob("*")
        if path.is_file()
        and not path.is_symlink()
        and path.suffix.lower() in MARKDOWN_SUFFIXES
        and ".git" not in path.relative_to(source).parts
        and path.resolve() != output
    ]
    return sorted(
        files,
        key=lambda path: (
            path.relative_to(source).as_posix().casefold(),
            path.relative_to(source).as_posix(),
        ),
    )


def _escape_label(value: str) -> str:
    for character in "\\[]*_~`":
        value = value.replace(character, f"\\{character}")
    return value


def _display_folder(value: str) -> str:
    return value.replace("_", " ").replace("-", " ").strip() or value


def _navigation_lines(
    documents: list[tuple[Path, str, list[tuple[int, str, str]]]],
    source: Path,
    output: Path,
) -> list[str]:
    tree: dict = {"folders": {}, "pages": []}
    for path, title, headings in documents:
        relative = path.relative_to(source)
        node = tree
        for folder in relative.parts[:-1]:
            node = node["folders"].setdefault(folder, {"folders": {}, "pages": []})
        node["pages"].append((path, title, headings))

    def render(node: dict, depth: int) -> list[str]:
        entries: list[tuple[str, str, str, object]] = []
        entries.extend(
            (path.name.casefold(), path.name, "page", (path, title, headings))
            for path, title, headings in node["pages"]
        )
        entries.extend(
            (name.casefold(), name, "folder", (name, folder))
            for name, folder in node["folders"].items()
        )
        lines: list[str] = []
        for _, name, kind, item in sorted(
            entries, key=lambda entry: (entry[0], entry[1], entry[2])
        ):
            indent = "  " * depth
            if kind == "page":
                path, title, headings = item
                relative = Path(os.path.relpath(path, output.parent)).as_posix()
                href = quote(relative, safe="/@:+-._~")
                lines.append(f"{indent}- [{_escape_label(title)}]({href})")
                if headings:
                    for level, heading, anchor in headings:
                        heading_depth = level - 1
                        heading_indent = "  " * (depth + heading_depth)
                        heading_href = f"{href}#{quote(anchor, safe='-._~')}"
                        lines.append(
                            f"{heading_indent}- [{_escape_label(heading)}]({heading_href})"
                        )
            else:
                folder_name, folder = item
                label = _escape_label(_display_folder(folder_name))
                lines.append(f"{indent}- **{label}**")
                lines.extend(render(folder, depth + 1))
        return lines

    return render(tree, 0)


def build_navigation_index(
    source: Path,
    output: Path,
    title: str | None = None,
    warnings: list[str] | None = None,
) -> Path:
    """Write a hierarchical Markdown index for ``source`` and return ``output``."""
    source = Path(source).resolve()
    output = Path(output).resolve()
    if not source.is_dir():
        raise ValueError(f"Markdown 文档目录不存在：{source}")
    if output.exists() and output.is_dir():
        raise ValueError(f"导航索引输出路径必须是文件：{output}")

    if output.exists():
        try:
            existing = output.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as error:
            raise ValueError(f"导航索引目标不是有效的 UTF-8 文件：{output}") from error
        if not existing.startswith(_GENERATED_MARKER + "\n"):
            raise ValueError(f"拒绝覆盖非 Doc Forge 生成的 Markdown 文件：{output}")

    paths = _discover_markdown(source, output)
    if not paths:
        raise ValueError(f"目录中没有 Markdown 文档：{source}")

    document_warnings: list[str] = []
    parser = _make_markdown("en")
    documents = [
        (path, *_read_document(path, source, parser, document_warnings))
        for path in paths
    ]
    if warnings is not None:
        warnings.extend(document_warnings)
    heading = (
        title or source.name.replace("-", " ").replace("_", " ").strip() or "文档导航"
    ).strip()
    if not heading:
        raise ValueError("导航索引标题不能为空")
    lines = [_GENERATED_MARKER, "", f"# {_escape_label(heading)}", ""]
    lines.extend(_navigation_lines(documents, source, output))
    content = "\n".join(lines).rstrip() + "\n"

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=output.parent,
            prefix=f".{output.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(content)
        temporary_path.replace(output)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
    return output


__all__ = ["build_navigation_index"]
