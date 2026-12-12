#!/usr/bin/env python3
"""Exercise glossary generation with the real Doc Forge CLI."""

from __future__ import annotations

import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]


def _command_prefix() -> list[str]:
    executable = shutil.which("doc-forge")
    if executable:
        return [executable]
    return [sys.executable, "-m", "doc_forge.cli"]


def _run_cli(source: Path, terms_file: Path, output: Path) -> None:
    command = [
        *_command_prefix(),
        "glossary",
        str(source),
        "--terms-file",
        str(terms_file),
        "--out",
        str(output),
    ]
    print(f"COMMAND: {shlex.join(command)}")
    result = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    if result.returncode:
        raise RuntimeError(f"doc-forge glossary failed with exit code {result.returncode}")
    if not output.is_file():
        raise FileNotFoundError(f"glossary CLI did not create its output: {output}")


def _check_markdown(output: Path, source: Path) -> None:
    markdown = output.read_text(encoding="utf-8")
    expected_counts = {
        "发布窗口": 5,
        "回滚点": 3,
        "校验和": 5,
        "变更记录": 4,
        "恢复演练": 3,
        "只读模式": 2,
    }
    for term, count in expected_counts.items():
        section_start = markdown.find(f"## {term}\n")
        if section_start < 0:
            raise AssertionError(f"glossary Markdown has no section for {term!r}")
        section_end = markdown.find("\n## ", section_start + 1)
        section = markdown[section_start:] if section_end < 0 else markdown[section_start:section_end]
        if not re.search(rf"^出现次数：{count}\s*$", section, re.MULTILINE):
            raise AssertionError(
                f"glossary Markdown does not report {count} occurrences of {term!r}"
            )

    links = re.findall(r"\[[^\]]+\]\(([^)]+)\)", markdown)
    source_link = next(
        (target for target in links if unquote(target).endswith("发布流程.md#L7")), None
    )
    if source_link is None:
        raise AssertionError(
            "glossary Markdown has no clickable source location for 发布流程.md#L7"
        )
    linked_path = (output.parent / unquote(source_link.partition("#")[0])).resolve()
    if linked_path != (source / "发布流程.md").resolve():
        raise AssertionError(f"source link resolves to the wrong file: {linked_path}")

    print("PASS glossary rows report Chinese term counts 5, 3, 5, 4, 3, and 2")
    print(f"PASS source location resolves to {source_link}")


def main() -> int:
    with tempfile.TemporaryDirectory(
        prefix="doc-forge-glossary-smoke-", dir=tempfile.gettempdir()
    ) as temporary:
        work = Path(temporary)
        source = ROOT / "examples/glossary/documents"
        terms_file = ROOT / "examples/glossary/terms.txt"
        output = work / "glossary.md"
        _run_cli(source, terms_file, output)
        _check_markdown(output, source)

    print("Glossary smoke passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
