from __future__ import annotations

import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree


def test_epub_exports_ordered_chapters_with_images_code_and_local_links(
    tmp_path: Path,
) -> None:
    source = tmp_path / "handbook"
    (source / "chapters").mkdir(parents=True)
    (source / "assets").mkdir()
    (source / "doc-forge.toml").write_text(
        'title = "Field Manual"\nnav_order = ["chapters/setup.md", "index.md"]\n',
        encoding="utf-8",
    )
    (source / "index.md").write_text(
        "# Welcome\n\nRead the [setup chapter](chapters/setup.md#install).\n",
        encoding="utf-8",
    )
    (source / "chapters" / "setup.md").write_text(
        "# Setup\n\n## Install\n\n![Map](../assets/map.svg)\n\n"
        "```python\nprint('ready')\n```\n\n<iframe src=\"https://example.org/map\"></iframe>\n",
        encoding="utf-8",
    )
    (source / "assets" / "map.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
        '<circle cx="8" cy="8" r="6"/></svg>',
        encoding="utf-8",
    )
    output = tmp_path / "field-manual.epub"

    result = subprocess.run(
        [
            "doc-forge",
            "epub",
            str(source),
            "--out",
            str(output),
            "--title",
            "Reader Field Manual",
            "--author",
            "Documentation Team",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert output.is_file()
    with zipfile.ZipFile(output) as epub:
        entries = epub.infolist()
        assert entries[0].filename == "mimetype"
        assert entries[0].compress_type == zipfile.ZIP_STORED
        assert epub.read("mimetype") == b"application/epub+zip"
        names = epub.namelist()
        nav_path = next(name for name in names if name.endswith("nav.xhtml"))
        nav = epub.read(nav_path).decode("utf-8")
        assert nav.index('href="chapters/setup.xhtml"') < nav.index(
            'href="index.xhtml"'
        )
        assert "Install" in nav

        package_path = next(name for name in names if name.endswith(".opf"))
        package = ElementTree.fromstring(epub.read(package_path))
        opf = "{http://www.idpf.org/2007/opf}"
        dc = "{http://purl.org/dc/elements/1.1/}"
        assert package.find(f"{opf}metadata/{dc}title").text == "Reader Field Manual"
        assert package.find(f"{opf}metadata/{dc}creator").text == "Documentation Team"
        nav_item = package.find(f"{opf}manifest/{opf}item[@id='nav']")
        assert nav_item is not None and nav_item.get("properties") == "nav"
        manifest = {
            item.get("id"): item for item in package.findall(f"{opf}manifest/{opf}item")
        }
        spine_pages = [
            manifest[item.get("idref")].get("href")
            for item in package.findall(f"{opf}spine/{opf}itemref")
        ]
        assert spine_pages[:2] == ["chapters/setup.xhtml", "index.xhtml"]

        index = epub.read("OEBPS/index.xhtml").decode("utf-8")
        setup = epub.read("OEBPS/chapters/setup.xhtml").decode("utf-8")
        for name in names:
            if name.endswith(".xhtml"):
                ElementTree.fromstring(epub.read(name))
        assert 'href="chapters/setup.xhtml#install"' in index
        assert 'id="install"' in setup
        assert 'src="../assets/map.svg"' in setup
        assert 'class="codehilite"' in setup
        assert "print" in setup and "ready" in setup
        assert "Interactive content is unavailable in this EPUB" in setup
        assert "OEBPS/assets/map.svg" in names
