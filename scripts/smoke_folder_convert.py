#!/usr/bin/env python3
"""Run an end-to-end smoke check for folder-to-DOCX conversion."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

from docx import Document


ROOT = Path(__file__).resolve().parents[1]


def run_folder_convert(source: Path, output: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge",
            "convert-batch",
            str(source),
            "--format",
            "docx",
            "--out",
            str(output),
        ],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


def combined_output(result: subprocess.CompletedProcess[str]) -> str:
    return result.stdout + result.stderr


def print_result(result: subprocess.CompletedProcess[str]) -> None:
    print(f"--- folder conversion output (exit {result.returncode}) ---")
    if result.stdout:
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    if result.stderr:
        print(
            result.stderr,
            end="" if result.stderr.endswith("\n") else "\n",
            file=sys.stderr,
        )


def require_readable_docx(path: Path, heading_text: str, body_text: str) -> None:
    if not path.is_file():
        raise AssertionError(f"Successful DOCX is missing: {path}")

    document = Document(path)
    paragraphs = {paragraph.text: paragraph for paragraph in document.paragraphs}
    heading = paragraphs.get(heading_text)
    if heading is None or heading.style.name != "Heading 1":
        raise AssertionError(f"DOCX heading is missing or has the wrong style: {path}")
    if body_text not in paragraphs:
        raise AssertionError(f"DOCX body text is missing: {path}")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="doc-forge-folder-convert-smoke-") as temporary:
        scratch = Path(temporary)
        source = scratch / "markdown"
        output = scratch / "docx"
        nested = source / "chapters"
        nested.mkdir(parents=True)

        overview = source / "overview.md"
        overview.write_text(
            "# Folder Overview\n\nThis document converts successfully.\n",
            encoding="utf-8",
        )
        guide = nested / "guide.markdown"
        guide.write_text(
            "# Nested Guide\n\nThe nested document converts successfully.\n",
            encoding="utf-8",
        )
        unsupported_docx = source / "reference.docx"
        unsupported_docx.write_bytes(b"Existing Word source; do not modify.")
        unsupported_pdf = nested / "appendix.pdf"
        unsupported_pdf.write_bytes(b"Existing PDF source; do not modify.")
        original_inputs = {
            path: path.read_bytes()
            for path in (overview, guide, unsupported_docx, unsupported_pdf)
        }

        result = run_folder_convert(source, output)
        print_result(result)
        if result.returncode != 1:
            raise AssertionError(
                f"Expected unsupported input to produce exit code 1, got {result.returncode}"
            )

        output_text = combined_output(result)
        if re.search(r"成功\s+2\s+个文件，失败\s+2\s+个文件", output_text) is None:
            raise AssertionError("Expected summary of 2 successful files and 2 failures")
        if "overview.docx" not in output_text or "chapters/guide.docx" not in output_text:
            raise AssertionError("CLI output does not list both successful output files")
        if "reference.docx" not in output_text or "appendix.pdf" not in output_text:
            raise AssertionError("CLI output does not identify both unsupported inputs")
        if "不支持的输入文档格式" not in output_text:
            raise AssertionError("CLI output does not explain why the input is unsupported")

        expected_outputs = {Path("overview.docx"), Path("chapters/guide.docx")}
        actual_outputs = {
            path.relative_to(output) for path in output.rglob("*.docx")
        }
        if actual_outputs != expected_outputs:
            raise AssertionError(
                f"Expected DOCX outputs {sorted(expected_outputs)}, got {sorted(actual_outputs)}"
            )
        require_readable_docx(
            output / "overview.docx",
            "Folder Overview",
            "This document converts successfully.",
        )
        require_readable_docx(
            output / "chapters" / "guide.docx",
            "Nested Guide",
            "The nested document converts successfully.",
        )
        for path, original_content in original_inputs.items():
            if path.read_bytes() != original_content:
                raise AssertionError(f"Folder conversion modified its input: {path}")

        print(
            "PASS folder conversion created and reopened 2 DOCX files, reported "
            "2 unsupported files, and preserved all source files"
        )


if __name__ == "__main__":
    main()
