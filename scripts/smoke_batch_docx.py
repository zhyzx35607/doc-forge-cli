#!/usr/bin/env python3
"""Run an end-to-end smoke check for directory-to-DOCX batch export."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from docx import Document


ROOT = Path(__file__).resolve().parents[1]


def run_batch(source: Path, output: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge",
            "docx-batch",
            str(source),
            "--out",
            str(output),
        ],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


def require_success(result: subprocess.CompletedProcess[str]) -> None:
    if result.returncode:
        raise RuntimeError(
            f"docx-batch failed with exit code {result.returncode}:\n"
            f"{result.stdout}{result.stderr}"
        )


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="doc-forge-batch-docx-smoke-") as temporary:
        scratch = Path(temporary)
        source = scratch / "markdown"
        output = scratch / "docx"
        source.mkdir()
        (source / "guide.md").write_text(
            "# Batch Guide\n\n"
            "This paragraph came through the batch CLI.\n\n"
            "- Batch list item\n",
            encoding="utf-8",
        )
        (source / "notes.md").write_text(
            "# Batch Notes\n\n"
            "This is the second exported document.\n",
            encoding="utf-8",
        )

        result = run_batch(source, output)
        require_success(result)
        print("--- successful batch CLI output ---")
        print(result.stdout, end="")

        expected_outputs = {"guide.docx", "notes.docx"}
        actual_outputs = {path.name for path in output.glob("*.docx")}
        if actual_outputs != expected_outputs:
            raise AssertionError(
                f"Expected {sorted(expected_outputs)}, got {sorted(actual_outputs)}"
            )

        guide = Document(output / "guide.docx")
        guide_paragraphs = {paragraph.text: paragraph for paragraph in guide.paragraphs}
        heading = guide_paragraphs.get("Batch Guide")
        if heading is None or heading.style.name != "Heading 1":
            raise AssertionError("DOCX heading content or style does not match")
        if "This paragraph came through the batch CLI." not in guide_paragraphs:
            raise AssertionError("DOCX body text is missing")
        list_item = guide_paragraphs.get("Batch list item")
        if list_item is None or list_item.style.name != "List Bullet":
            raise AssertionError("DOCX list content or style does not match")
        if list_item._p.pPr is None or list_item._p.pPr.numPr is None:
            raise AssertionError("DOCX list is missing numbering properties")
        print(
            "PASS reopened guide.docx: Heading 1 'Batch Guide', body paragraph, "
            "and List Bullet item verified"
        )

        notes = Document(output / "notes.docx")
        notes_paragraphs = {paragraph.text: paragraph for paragraph in notes.paragraphs}
        notes_heading = notes_paragraphs.get("Batch Notes")
        if notes_heading is None or notes_heading.style.name != "Heading 1":
            raise AssertionError("Second DOCX heading content or style does not match")
        if "This is the second exported document." not in notes_paragraphs:
            raise AssertionError("Second DOCX body text is missing")
        print("PASS reopened notes.docx: Heading 1 and body paragraph verified")

        partial_source = scratch / "partial-markdown"
        partial_source.mkdir()
        (partial_source / "available.md").write_text(
            "# Available Document\n\nThis file should still convert.\n",
            encoding="utf-8",
        )
        (partial_source / "missing-image.md").write_text(
            "# Missing Image\n\n![missing](missing.png)\n",
            encoding="utf-8",
        )
        partial_output = scratch / "partial-docx"
        partial = run_batch(partial_source, partial_output)
        print("--- partial-failure batch CLI output ---")
        print(partial.stdout, end="")
        if partial.stderr:
            print(partial.stderr, end="", file=sys.stderr)
        if partial.returncode != 1:
            raise AssertionError(
                f"Expected partial conversion exit code 1, got {partial.returncode}"
            )
        if "成功 1 个，失败 1 个" not in partial.stdout:
            raise AssertionError("Partial conversion summary is missing")
        if "available.docx" not in partial.stdout or "missing-image.md" not in partial.stdout:
            raise AssertionError("Partial conversion output paths are missing")
        if not (partial_output / "available.docx").is_file():
            raise AssertionError("Successful output was lost after a neighboring failure")
        if (partial_output / "missing-image.docx").exists():
            raise AssertionError("Failed conversion unexpectedly left a DOCX file")
        print("PASS partial failure retained the successful DOCX and reported 1 failure")

        missing_source = scratch / "missing"
        failure = run_batch(missing_source, scratch / "failure-output")
        if failure.returncode == 0:
            raise AssertionError("docx-batch unexpectedly succeeded for a missing input directory")

        print("PASS docx-batch rejected a missing source directory")


if __name__ == "__main__":
    main()
