from __future__ import annotations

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


def run_build(source: Path, output: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["doc-forge", "build", str(source), "--out", str(output)],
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
