from __future__ import annotations

import re
import subprocess
from pathlib import Path

from doc_forge import cli


def make_handbook(root: Path) -> Path:
    source = root / "source"
    (source / "guides").mkdir(parents=True)
    (source / "images").mkdir()
    (source / "doc-forge.toml").write_text(
        'title = "Field Manual"\nnav_order = ["guides/setup.md", "index.md"]\n',
        encoding="utf-8",
    )
    (source / "index.md").write_text(
        "# Welcome\n\nSee [setup](guides/setup.md#install). "
        "Missing: [old page](missing.md).\n",
        encoding="utf-8",
    )
    (source / "guides" / "setup.md").write_text(
        "# Setup\n\n## Install\n\nUse the amber compass to align the map.\n\n"
        "```python\nprint('ready')\n```\n\n![Map](../images/map.svg)\n",
        encoding="utf-8",
    )
    (source / "images" / "map.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
        '<circle cx="8" cy="8" r="6"/></svg>',
        encoding="utf-8",
    )
    return source


def run_build(
    source: Path, output: Path, *, reader_notes: bool = False
) -> subprocess.CompletedProcess[str]:
    command = ["doc-forge", "build", str(source), "--out", str(output)]
    if reader_notes:
        command.append("--reader-notes")
    return subprocess.run(
        command,
        text=True,
        capture_output=True,
        check=False,
    )


def test_build_writes_navigable_handbook_and_reports_broken_link(tmp_path: Path) -> None:
    source = make_handbook(tmp_path)
    output = tmp_path / "site"

    result = run_build(source, output)

    assert result.returncode == 0, result.stderr
    assert "missing.md" in result.stdout + result.stderr
    assert (output / "index.html").is_file()
    assert (output / "guides" / "setup.html").is_file()
    assert (output / "images" / "map.svg").is_file()
    assert (output / "handbook.zip").is_file()

    home = (output / "index.html").read_text(encoding="utf-8")
    setup = (output / "guides" / "setup.html").read_text(encoding="utf-8")
    assert "Field Manual" in home
    assert home.index('href="guides/setup.html"') < home.index('href="index.html"')
    assert 'href="guides/setup.html#install"' in home
    assert 'id="install"' in setup
    assert 'href="#install"' in setup
    assert 'src="../images/map.svg"' in setup
    assert 'class="codehilite"' in setup
    assert "<span class=" in setup


def test_search_index_contains_page_text(tmp_path: Path) -> None:
    source = make_handbook(tmp_path)
    output = tmp_path / "site"

    result = run_build(source, output)

    assert result.returncode == 0, result.stderr
    search_page = output / "_docforge" / "search.html"
    assert search_page.is_file(), "build should include local search"
    search_html = search_page.read_text(encoding="utf-8").lower()
    assert 'id="handbook-index"' in search_html
    assert "amber compass" in search_html


def test_reader_notes_are_opt_in(tmp_path: Path) -> None:
    source = make_handbook(tmp_path)
    output = tmp_path / "site"

    plain_result = run_build(source, output)

    assert plain_result.returncode == 0, plain_result.stderr
    assert not (output / "_docforge" / "reader-notes.js").exists()
    assert "reader-notes" not in (output / "guides" / "setup.html").read_text(encoding="utf-8")

    notes_result = run_build(source, output, reader_notes=True)

    assert notes_result.returncode == 0, notes_result.stderr
    assert (output / "_docforge" / "reader-notes.js").is_file()
    assert (output / "_docforge" / "reader-notes.css").is_file()
    setup = (output / "guides" / "setup.html").read_text(encoding="utf-8")
    assert "reader-notes.js" in setup
    assert 'id="reader-notes-panel"' in setup
    handbook_id = re.search(r'data-handbook-id="([^"]+)"', setup).group(1)

    (source / "appendix.md").write_text("# Appendix\n", encoding="utf-8")
    rebuild_result = run_build(source, output, reader_notes=True)

    assert rebuild_result.returncode == 0, rebuild_result.stderr
    rebuilt_setup = (output / "guides" / "setup.html").read_text(encoding="utf-8")
    assert re.search(r'data-handbook-id="([^"]+)"', rebuilt_setup).group(1) == handbook_id


def test_release_notes_cli_passes_range_and_editing_options(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "handbook"
    source.mkdir()
    calls: list[tuple[Path, str, str, bool, list[str]]] = []

    def create_release_notes(
        handbook: Path,
        from_ref: str,
        to_ref: str,
        *,
        hide_housekeeping: bool = False,
        highlights: list[str] | None = None,
    ) -> Path:
        calls.append((handbook, from_ref, to_ref, hide_housekeeping, highlights or []))
        return handbook / "releases" / "draft.md"

    monkeypatch.setattr(cli, "create_release_notes", create_release_notes)

    result = cli.main([
        "release-notes",
        "--from", "v1.0",
        "--to", "v1.1",
        "--source", str(source),
        "--hide-housekeeping",
        "--highlight", "New search",
        "--highlight", "Faster builds",
    ])

    assert result == 0
    assert calls == [(source.resolve(), "v1.0", "v1.1", True, ["New search", "Faster builds"])]
