"""Build a Markdown navigation page from a directory of documents."""

from __future__ import annotations

import os
from pathlib import Path
import re
import tempfile
from urllib.parse import quote

from markdown_it import MarkdownIt

from doc_forge.render import MARKDOWN_SUFFIXES

_GENERATED_MARKER = "<!-- doc-forge:navigation-index -->"
_FRONT_MATTER_END = re.compile(r"(?m)^[ \t]*(?:---|\.\.\.)[ \t]*\r?$")


def _document_body(markdown: str) -> str:
    markdown = markdown.removeprefix("\ufeff")
    lines = markdown.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return markdown

    for index, line in enumerate(lines[1:], start=1):
        if _FRONT_MATTER_END.fullmatch(line.rstrip("\n")):
            return "".join(lines[index + 1 :])
    return markdown


def _inline_text(token) -> str:
    if not token.children:
        return token.content

    parts: list[str] = []
    for child in token.children:
        if child.type in {"text", "code_inline", "image"}:
            parts.append(child.content)
        elif child.type in {"softbreak", "hardbreak"}:
            parts.append(" ")
        elif child.type == "html_inline":
            parts.append(re.sub(r"<[^>]*>", "", child.content))
    return " ".join("".join(parts).split())


def _document_title(path: Path, source: Path) -> str:
    try:
        markdown = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(f"Markdown 文档不是有效的 UTF-8 文件：{path}") from error

    tokens = MarkdownIt("commonmark").parse(_document_body(markdown))
    for index, token in enumerate(tokens):
        if token.type == "heading_open" and token.tag == "h1" and index + 1 < len(tokens):
            title = _inline_text(tokens[index + 1]).strip()
            if title:
                return title
    return path.relative_to(source).stem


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
    documents: list[tuple[Path, str]], source: Path, output: Path
) -> list[str]:
    tree: dict = {"folders": {}, "pages": []}
    for path, title in documents:
        relative = path.relative_to(source)
        node = tree
        for folder in relative.parts[:-1]:
            node = node["folders"].setdefault(folder, {"folders": {}, "pages": []})
        node["pages"].append((path, title))

    def render(node: dict, depth: int) -> list[str]:
        entries: list[tuple[str, str, str, object]] = []
        entries.extend((path.name.casefold(), path.name, "page", (path, title)) for path, title in node["pages"])
        entries.extend((name.casefold(), name, "folder", (name, folder)) for name, folder in node["folders"].items())
        lines: list[str] = []
        for _, name, kind, item in sorted(entries, key=lambda entry: (entry[0], entry[1], entry[2])):
            indent = "  " * depth
            if kind == "page":
                path, title = item
                relative = Path(os.path.relpath(path, output.parent)).as_posix()
                href = quote(relative, safe="/@:+-._~")
                lines.append(f"{indent}- [{_escape_label(title)}]({href})")
            else:
                folder_name, folder = item
                label = _escape_label(_display_folder(folder_name))
                lines.append(f"{indent}- **{label}**")
                lines.extend(render(folder, depth + 1))
        return lines

    return render(tree, 0)


def build_navigation_index(source: Path, output: Path, title: str | None = None) -> Path:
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

    documents = [(path, _document_title(path, source)) for path in paths]
    heading = (title or source.name.replace("-", " ").replace("_", " ").strip() or "文档导航").strip()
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
