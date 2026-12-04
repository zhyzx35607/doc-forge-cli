"""Export one handbook directly as an EPUB 3 file."""

from __future__ import annotations

import tempfile
from pathlib import Path

from doc_forge.publish import publish


def export_epub(
    source: Path, output: Path, title: str, author: str
) -> tuple[Path, list[str]]:
    """Build an EPUB and place it at the requested output file."""
    source = Path(source).resolve()
    output = Path(output).resolve()
    if not source.is_dir():
        raise ValueError(f"Markdown source directory does not exist: {source}")
    if output.suffix.lower() != ".epub":
        raise ValueError("EPUB output path must end in .epub")
    if source == output or source in output.parents or output in source.parents:
        raise ValueError("EPUB output file must be outside the source handbook")
    if not title.strip() or not author.strip():
        raise ValueError("Publication title and author must be non-empty")

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".docforge-epub-", dir=output.parent
    ) as temporary:
        stage = Path(temporary)
        messages = publish(source, stage, ("epub",), title, author, None, "A4")
        generated = next(stage.glob("*.epub"))
        generated.replace(output)
    warnings = [
        message
        for message in messages
        if not message.startswith("Built portable EPUB in ")
    ]
    return output, warnings
