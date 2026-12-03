from __future__ import annotations

import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from pypdf import PdfReader


def test_publish_all_formats_preserves_handbook_content(tmp_path: Path) -> None:
    source = Path(__file__).parents[1] / "examples" / "handbook"
    output = tmp_path / "publication"
    result = subprocess.run(
        [
            "doc-forge",
            "publish",
            str(source),
            "--format",
            "all",
            "--out",
            str(output),
            "--cover",
            str(source / "assets" / "offline-map.svg"),
            "--page-size",
            "Letter",
            "--title",
            "Publication Smoke Test",
            "--author",
            "Documentation Team",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "Built searchable HTML handbook" in result.stdout
    assert "Built print-ready PDF" in result.stdout
    assert "Built portable EPUB" in result.stdout

    html_output = output / "html"
    assert (html_output / "index.html").is_file()
    assert (html_output / "_docforge" / "search.html").is_file()
    html_index = (html_output / "index.html").read_text(encoding="utf-8")
    assert 'name="author" content="Documentation Team"' in html_index
    assert 'name="docforge:source-version" content="1.0.0"' in html_index
    markdown_page = (html_output / "reference" / "markdown.html").read_text(encoding="utf-8")
    assert 'class="codehilite"' in markdown_page
    assert "src=\"../assets/offline-map.svg\"" in (
        html_output / "guides" / "publishing.html"
    ).read_text(encoding="utf-8")

    pdf_path = output / "publication-smoke-test.pdf"
    assert pdf_path.is_file()
    pdf = PdfReader(pdf_path)
    pdf_text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    assert "Field Guide to Doc Forge" in pdf_text
    assert "Publication Smoke Test" in pdf_text
    assert "Contents" in pdf_text
    assert "Keep your artwork local" in pdf_text
    assert "from pathlib import Path" in pdf_text
    assert "1.0.0" in pdf_text
    assert pdf.metadata.title == "Publication Smoke Test"
    assert pdf.metadata.author == "Documentation Team"
    assert "1.0.0" in str(pdf.metadata)
    assert round(float(pdf.pages[0].mediabox.width)) == 612
    assert round(float(pdf.pages[0].mediabox.height)) == 792
    assert any(page.get("/Annots") for page in pdf.pages)

    epub_path = output / "publication-smoke-test.epub"
    assert epub_path.is_file()
    with zipfile.ZipFile(epub_path) as epub:
        assert epub.read("mimetype") == b"application/epub+zip"
        names = epub.namelist()
        nav_path = next(name for name in names if name.endswith("nav.xhtml"))
        nav = ElementTree.fromstring(epub.read(nav_path))
        nav_text = " ".join(nav.itertext())
        assert "Make your first build" in nav_text
        assert "Markdown reference" in nav_text
        package_path = next(name for name in names if name.endswith(".opf"))
        package_xml = ElementTree.fromstring(epub.read(package_path))
        opf_namespace = "{http://www.idpf.org/2007/opf}"
        nav_item = package_xml.find(f"{opf_namespace}manifest/{opf_namespace}item[@id='nav']")
        assert nav_item is not None
        assert nav_item.get("properties") == "nav"
        package = epub.read(package_path).decode("utf-8")
        assert "Publication Smoke Test" in package
        assert "Documentation Team" in package
        assert "1.0.0" in package
        assert any(name.endswith("offline-map.svg") for name in names)
        assert any(name.endswith("docforge-cover.svg") for name in names)
        xhtml_pages = [name for name in names if name.endswith(".xhtml") and name != nav_path]
        page_content = "\n".join(epub.read(name).decode("utf-8") for name in xhtml_pages)
        for name in names:
            if name.endswith(".xhtml"):
                ElementTree.fromstring(epub.read(name))
        assert "class=\"codehilite\"" in page_content
        assert "Make your first build" in page_content
        assert 'href="guides/first-build.xhtml"' in page_content
        assert 'src="../assets/offline-map.svg"' in page_content
