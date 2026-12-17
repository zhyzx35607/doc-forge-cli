"""Convert Markdown files in a directory to a selected document format."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from doc_forge.render import MARKDOWN_SUFFIXES


_FORMAT_EXTENSIONS = {
    "docx": ".docx",
    "html": ".html",
    "pdf": ".pdf",
    "epub": ".epub",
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

    sources = sorted(
        (
            path
            for path in source_dir.rglob("*")
            if path.is_file() and path.suffix.casefold() in MARKDOWN_SUFFIXES
        ),
        key=lambda path: path.relative_to(source_dir).as_posix(),
    )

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

    for markdown_source in sources:
        target = output_dir / markdown_source.relative_to(source_dir).with_suffix(extension)
        try:
            target = target.resolve()
            if target in claimed_outputs:
                raise ValueError(f"{selected_format.upper()} output path collision: {target}")
            claimed_outputs.add(target)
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
