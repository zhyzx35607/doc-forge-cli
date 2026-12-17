"""Convert Markdown files in a directory to a selected document format."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from doc_forge.render import MARKDOWN_SUFFIXES


_FORMAT_EXTENSIONS = {
    "docx": ".docx",
    "html": ".html",
    "pdf": ".pdf",
    "epub": ".epub",
}
_DOCUMENT_SUFFIXES = {
    ".adoc",
    ".asciidoc",
    ".csv",
    ".doc",
    ".docm",
    ".docx",
    ".dot",
    ".dotm",
    ".dotx",
    ".epub",
    ".htm",
    ".html",
    ".odt",
    ".ott",
    ".pdf",
    ".ppt",
    ".pptx",
    ".rtf",
    ".rst",
    ".tex",
    ".text",
    ".txt",
    ".xls",
    ".xlsx",
}


def convert_directory(
    source: Path, output: Path, format: str
) -> tuple[list[Path], list[tuple[Path, str]], list[tuple[Path, str]]]:
    """Convert Markdown files recursively, keeping their relative paths."""
    selected_format = format.strip().casefold() if isinstance(format, str) else ""
    if selected_format not in _FORMAT_EXTENSIONS:
        supported = ", ".join(_FORMAT_EXTENSIONS)
        raise ValueError(f"Unsupported output format {format!r}; choose from {supported}")

    source_dir = Path(source).expanduser().resolve()
    output_dir = Path(output).expanduser().resolve()
    if not source_dir.is_dir():
        raise ValueError(f"Markdown source directory does not exist: {source_dir}")

    output_is_nested = output_dir != source_dir and output_dir.is_relative_to(source_dir)
    sources: list[tuple[Path, bool]] = []
    source_files: set[Path] = set()
    for directory, child_directories, filenames in os.walk(source_dir):
        current_directory = Path(directory)
        if output_is_nested:
            child_directories[:] = [
                child
                for child in child_directories
                if not (current_directory / child).is_relative_to(output_dir)
            ]
        for filename in filenames:
            path = current_directory / filename
            if output_is_nested and path.is_relative_to(output_dir):
                continue
            if not path.is_file():
                continue
            resolved_path = path.resolve()
            source_files.add(resolved_path)
            suffix = path.suffix.casefold()
            if suffix in MARKDOWN_SUFFIXES:
                sources.append((path, True))
            elif suffix in _DOCUMENT_SUFFIXES:
                sources.append((path, False))
    sources.sort(key=lambda item: item[0].relative_to(source_dir).as_posix())

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise ValueError(f"Cannot create output directory {output_dir}: {error}") from error

    if selected_format == "docx":
        from doc_forge.docx_export import export_docx

        exporter: Callable = export_docx
    elif selected_format == "html":
        from doc_forge.html_export import export_html

        exporter = export_html
    elif selected_format == "pdf":
        from doc_forge.pdf_export import export_pdf

        exporter = export_pdf
    else:
        from doc_forge.epub_export import export_epub

        exporter = export_epub

    converted: list[Path] = []
    errors: list[tuple[Path, str]] = []
    warnings: list[tuple[Path, str]] = []
    claimed_outputs: set[Path] = set()
    extension = _FORMAT_EXTENSIONS[selected_format]

    for markdown_source, is_markdown in sources:
        if not is_markdown:
            suffix = markdown_source.suffix.casefold()
            errors.append(
                (
                    markdown_source,
                    f"不支持的输入文档格式 {suffix!r}；目前只支持 Markdown。",
                )
            )
            continue
        target = output_dir / markdown_source.relative_to(source_dir).with_suffix(extension)
        try:
            target = target.resolve()
            if target in claimed_outputs:
                raise ValueError(f"{selected_format.upper()} output path collision: {target}")
            claimed_outputs.add(target)
            if target in source_files:
                raise ValueError(f"{selected_format.upper()} output would overwrite a source file: {target}")
            result = exporter(markdown_source, target)
            if selected_format in {"pdf", "epub"}:
                converted_path, export_warnings = result
                warnings.extend((markdown_source, warning) for warning in export_warnings)
            else:
                converted_path = result
        except Exception as error:
            errors.append((markdown_source, str(error) or type(error).__name__))
        else:
            converted.append(converted_path)

    return converted, errors, warnings
