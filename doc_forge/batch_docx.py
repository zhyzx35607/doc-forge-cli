"""Convert a directory of Markdown files to editable Word documents."""

from __future__ import annotations

from pathlib import Path

from doc_forge.docx_export import export_docx


_MARKDOWN_SUFFIXES = {".md", ".markdown"}


def convert_directory(
    source_dir: Path, output_dir: Path
) -> tuple[list[Path], list[tuple[Path, str]]]:
    """Convert Markdown files recursively, collecting failures per input."""
    source_dir = Path(source_dir).expanduser().resolve()
    output_dir = Path(output_dir).expanduser().resolve()
    if not source_dir.is_dir():
        raise ValueError(f"Markdown source directory does not exist: {source_dir}")

    sources = sorted(
        (
            path
            for path in source_dir.rglob("*")
            if path.is_file() and path.suffix.lower() in _MARKDOWN_SUFFIXES
        ),
        key=lambda path: path.relative_to(source_dir).as_posix(),
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    converted: list[Path] = []
    errors: list[tuple[Path, str]] = []
    converted_outputs: set[Path] = set()

    for source in sources:
        output = output_dir / source.relative_to(source_dir).with_suffix(".docx")
        try:
            output = output.resolve()
            if output in converted_outputs:
                raise ValueError(f"DOCX output path collision: {output}")
            converted_output = export_docx(source, output)
        except Exception as error:
            errors.append((source, str(error)))
        else:
            converted.append(converted_output)
            converted_outputs.add(output)

    return converted, errors
