from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest


def test_extract_sections_cli_rejects_symlinked_output_paths(tmp_path: Path) -> None:
    source = tmp_path / "guide.md"
    source.write_text("# Guide\n\n## Focus\n\nKeep source.\n", encoding="utf-8")
    original = source.read_bytes()

    output_directory = tmp_path / "output-directory"
    output_directory.mkdir()
    dangling_target = tmp_path / "dangling-target.md"
    dangling_output = tmp_path / "dangling-output.md"
    parent_alias = tmp_path / "output-directory-alias"
    try:
        dangling_output.symlink_to(dangling_target)
        parent_alias.symlink_to(output_directory, target_is_directory=True)
    except (NotImplementedError, OSError) as error:
        pytest.skip(f"Symlinks are unavailable: {error}")

    for output in (dangling_output, parent_alias / "selected.md"):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "doc_forge.cli",
                "extract-sections",
                str(source),
                "--section",
                "focus",
                "--out",
                str(output),
            ],
            text=True,
            capture_output=True,
            check=False,
        )

        assert result.returncode == 2, result.stdout + result.stderr
        assert source.read_bytes() == original
        assert dangling_output.is_symlink()
        assert not dangling_target.exists()
        assert list(output_directory.iterdir()) == []


@pytest.mark.parametrize("loop_path", ["source", "output"])
def test_extract_sections_cli_reports_symlink_loops(
    tmp_path: Path, loop_path: str
) -> None:
    source = tmp_path / "guide.md"
    source.write_text("# Guide\n\n## Focus\n\nKeep source.\n", encoding="utf-8")
    original = source.read_bytes()
    loop = tmp_path / f"{loop_path}-loop.md"
    try:
        loop.symlink_to(loop)
    except (NotImplementedError, OSError) as error:
        pytest.skip(f"Symlinks are unavailable: {error}")

    input_path = loop if loop_path == "source" else source
    output_path = loop if loop_path == "output" else tmp_path / "selected.md"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "extract-sections",
            str(input_path),
            "--section",
            "focus",
            "--out",
            str(output_path),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 2, result.stdout + result.stderr
    assert "符号链接循环" in result.stderr
    assert "Traceback" not in result.stderr
    assert source.read_bytes() == original
    assert loop.is_symlink()
    assert not (tmp_path / "selected.md").exists()
