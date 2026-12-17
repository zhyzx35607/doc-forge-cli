#!/usr/bin/env python3
"""Run an end-to-end smoke check for multi-format batch conversion."""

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


def print_result(label: str, result: subprocess.CompletedProcess[str]) -> None:
    print(f"--- {label} (exit {result.returncode}) ---")
    if result.stdout:
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    if result.stderr:
        print(result.stderr, end="" if result.stderr.endswith("\n") else "\n", file=sys.stderr)


def combined_output(result: subprocess.CompletedProcess[str]) -> str:
    return result.stdout + result.stderr


def require_readable_docx(path: Path, expected_heading: str, expected_body: str) -> None:
    if not path.is_file():
        raise AssertionError(f"Successful DOCX is missing: {path}")

    document = Document(path)
    paragraphs = {paragraph.text: paragraph for paragraph in document.paragraphs}
    heading = paragraphs.get(expected_heading)
    if heading is None or heading.style.name != "Heading 1":
        raise AssertionError(f"DOCX heading is missing or has the wrong style: {path}")
    if expected_body not in paragraphs:
        raise AssertionError(f"DOCX body text is missing: {path}")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="doc-forge-batch-conversion-smoke-") as temporary:
        scratch = Path(temporary)
        source = scratch / "markdown"
        output = scratch / "docx"
        (source / "chapters").mkdir(parents=True)
        (source / "broken").mkdir()

        (source / "overview.md").write_text(
            "# Batch Overview\n\nThis document converts successfully.\n",
            encoding="utf-8",
        )
        (source / "chapters" / "guide.md").write_text(
            "# Nested Guide\n\nThe nested document converts successfully.\n",
            encoding="utf-8",
        )
        (source / "broken" / "missing-image.md").write_text(
            "# Missing Image\n\n![missing local image](not-present.png)\n",
            encoding="utf-8",
        )

        result = run_batch(source, output)
        print_result("convert-batch partial-failure output", result)
        if result.returncode != 1:
            raise AssertionError(
                f"Expected partial conversion exit code 1, got {result.returncode}"
            )

        output_text = combined_output(result)
        if "成功 2 个" not in output_text or "失败 1 个" not in output_text:
            raise AssertionError("Readable success/failure summary is missing")
        for visible_path in ("overview.docx", "chapters/guide.docx", "missing-image.md"):
            if visible_path not in output_text:
                raise AssertionError(f"CLI output does not show {visible_path}")
        if "图片文件不存在" not in output_text or "not-present.png" not in output_text:
            raise AssertionError("CLI output does not explain why the document failed")

        require_readable_docx(
            output / "overview.docx",
            "Batch Overview",
            "This document converts successfully.",
        )
        require_readable_docx(
            output / "chapters" / "guide.docx",
            "Nested Guide",
            "The nested document converts successfully.",
        )
        if (output / "broken" / "missing-image.docx").exists():
            raise AssertionError("Failed conversion unexpectedly left a DOCX file")
        print(
            "PASS convert-batch reported 2 successes and 1 failure; "
            "both DOCX files reopen with expected content and the failed DOCX is absent"
        )

        missing_source = scratch / "missing-input"
        missing = run_batch(missing_source, scratch / "missing-output")
        print_result("convert-batch missing-input output", missing)
        if missing.returncode != 2:
            raise AssertionError(
                f"Expected missing input to return exit code 2, got {missing.returncode}"
            )
        print("PASS convert-batch rejected a missing input directory")


if __name__ == "__main__":
    main()
