from __future__ import annotations

import re
import subprocess
from pathlib import Path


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


def test_api_reference_rerun_preserves_handwritten_pages(tmp_path: Path) -> None:
    source = make_handbook(tmp_path)
    manual = source / "api-reference" / "notes.md"
    manual.parent.mkdir()
    manual.write_text("# Maintainer notes\n", encoding="utf-8")
    specification = tmp_path / "openapi.json"
    specification.write_text(
        '{"openapi":"3.0.3","info":{"title":"Catalog","version":"1"},'
        '"paths":{"/items":{"get":{"tags":["Items"],"summary":"List items",'
        '"responses":{"200":{"description":"A list"}}}}}}',
        encoding="utf-8",
    )

    first = subprocess.run(
        ["doc-forge", "api-reference", str(specification), "--handbook", str(source)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert first.returncode == 0, first.stderr
    endpoint = source / "api-reference" / "tags" / "items" / "get-items.md"
    assert endpoint.is_file()

    # A new generation removes only old generated pages and keeps authored pages
    # alongside the generated section and elsewhere in the handbook.
    specification.write_text(
        '{"openapi":"3.0.3","info":{"title":"Catalog","version":"1"},"paths":{}}',
        encoding="utf-8",
    )
    second = subprocess.run(
        ["doc-forge", "api-reference", str(specification), "--handbook", str(source)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert second.returncode == 0, second.stderr
    assert not endpoint.exists()
    assert manual.read_text(encoding="utf-8") == "# Maintainer notes\n"
    assert (source / "guides" / "setup.md").is_file()
