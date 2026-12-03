from __future__ import annotations

import subprocess
from pathlib import Path


def make_handbook(root: Path, version: str) -> Path:
    source = root / "source"
    (source / "guides").mkdir(parents=True)
    if version == "old":
        pages = {
            "index.md": "# Welcome\n\nThe old handbook says keep the brass key nearby.\n",
            "guides/retired.md": "# Retired guide\n\nThis page has been removed.\n",
            "guides/moved.md": "# Offline setup\n\nKeep the copper compass beside the map.\n",
        }
    else:
        (source / "reference").mkdir()
        pages = {
            "index.md": "# Welcome\n\nThe new handbook says use the blue key instead.\n",
            "guides/current.md": "# Offline setup\n\nKeep the copper compass beside the map.\n",
            "reference/new.md": "# New reference\n\nThis page was added for the update.\n",
        }
    for relative, content in pages.items():
        page = source / relative
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(content, encoding="utf-8")
    return source


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["doc-forge", *args],
        text=True,
        capture_output=True,
        check=False,
    )


def build(source: Path, output: Path) -> None:
    result = run("build", str(source), "--out", str(output))
    assert result.returncode == 0, result.stderr


def test_diff_reports_page_changes_and_writes_markdown(tmp_path: Path) -> None:
    old_source = make_handbook(tmp_path / "old", "old")
    new_source = make_handbook(tmp_path / "new", "new")
    old_build = tmp_path / "old-build"
    new_build = tmp_path / "new-build"
    build(old_source, old_build)
    build(new_source, new_build)

    terminal = run("diff", str(old_build), str(new_build))

    assert terminal.returncode == 0, terminal.stderr
    report = terminal.stdout.lower()
    for expected in (
        "added",
        "reference/new",
        "this page was added",
        "removed",
        "guides/retired",
        "this page has been removed",
        "renamed",
        "guides/moved",
        "guides/current",
        "changed",
        "index",
        "brass key",
        "blue key",
    ):
        assert expected in report

    markdown_path = tmp_path / "release-notes.md"
    markdown = run(
        "diff",
        str(old_build),
        str(new_build),
        "--format",
        "markdown",
        "--out",
        str(markdown_path),
    )

    assert markdown.returncode == 0, markdown.stderr
    release_notes = markdown_path.read_text(encoding="utf-8").lower()
    assert "# handbook changes" in release_notes
    assert "reference/new" in release_notes
    assert "brass key" in release_notes
    assert "blue key" in release_notes
