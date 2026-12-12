from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import unquote, urlsplit

from doc_forge import cli
from doc_forge.frontmatter_catalog import build_catalog


def write_document(source: Path, relative: str, content: str) -> Path:
    document = source / relative
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_text(content, encoding="utf-8")
    return document


def test_build_catalog_renders_frontmatter_and_source_links(tmp_path: Path) -> None:
    source = tmp_path / "docs"
    source.mkdir()
    document = write_document(
        source,
        "guides/setup.md",
        "---\n"
        "title: Offline setup\n"
        "tags: [offline, setup]\n"
        "date: 2026-10-03\n"
        "category: Guides\n"
        "---\n\n"
        "# Setup details\n",
    )
    output = tmp_path / "catalog.html"

    result = build_catalog(source, output, "Team handbook")

    assert result == output
    assert result.is_file()
    html = result.read_text(encoding="utf-8")
    assert "Team handbook" in html
    assert "Offline setup" in html
    assert "offline" in html and "setup" in html
    assert "2026-10-03" in html
    assert "Guides" in html

    payload = html.split('<script type="application/json" id="catalog-data">', 1)[1]
    records = json.loads(payload.split("</script>", 1)[0])
    assert any(
        (result.parent / unquote(urlsplit(record["href"]).path)).resolve() == document.resolve()
        for record in records
    )


def test_catalog_uses_filename_when_frontmatter_is_missing(tmp_path: Path) -> None:
    source = tmp_path / "docs"
    source.mkdir()
    write_document(source, "legacy-guide.md", "A page without front matter.\n")
    output = tmp_path / "catalog.html"

    result = build_catalog(source, output)

    html = result.read_text(encoding="utf-8")
    assert "legacy-guide" in html
    assert "A page without front matter." in html


def test_catalog_cli_accepts_source_output_and_title(tmp_path: Path, capsys) -> None:
    source = tmp_path / "docs"
    source.mkdir()
    write_document(source, "index.md", "---\ntitle: Start here\n---\n\nWelcome.\n")
    output = tmp_path / "catalog.html"

    result = cli.main(["catalog", str(source), "--out", str(output), "--title", "Handbook index"])

    assert result == 0
    assert "已生成" in capsys.readouterr().out
    assert output.is_file()
    assert "Handbook index" in output.read_text(encoding="utf-8")
