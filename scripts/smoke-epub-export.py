#!/usr/bin/env python3
"""Build an EPUB with the installed CLI and check its structure in a browser."""

from __future__ import annotations

import argparse
import posixpath
import subprocess
import tempfile
import webbrowser
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

NS = {
    "container": "urn:oasis:names:tc:opendocument:xmlns:container",
    "opf": "http://www.idpf.org/2007/opf",
    "xhtml": "http://www.w3.org/1999/xhtml",
}


def check_epub(epub_path: Path) -> tuple[list[str], str]:
    with zipfile.ZipFile(epub_path) as archive:
        names = archive.namelist()
        assert names and names[0] == "mimetype", "mimetype must be the first EPUB entry"
        assert archive.read("mimetype") == b"application/epub+zip"
        assert archive.getinfo("mimetype").compress_type == zipfile.ZIP_STORED

        container = ElementTree.fromstring(archive.read("META-INF/container.xml"))
        package_path = unquote(
            container.find("container:rootfiles/container:rootfile", NS).get(
                "full-path"
            )
        )
        package_root = PurePosixPath(package_path).parent
        package = ElementTree.fromstring(archive.read(package_path))
        manifest = {
            item.get("id"): item
            for item in package.findall("opf:manifest/opf:item", NS)
        }
        for item in manifest.values():
            href = item.get("href")
            assert href, f"manifest item {item.get('id')} has no href"
            item_path = (package_root / unquote(urlsplit(href).path)).as_posix()
            assert item_path in names, f"manifest resource is missing: {item_path}"

        metadata = package.find("opf:metadata", NS)
        assert metadata is not None
        dc = "{http://purl.org/dc/elements/1.1/}"
        assert metadata.findtext(f"{dc}title") == "山海之间的离线手册"
        assert metadata.findtext(f"{dc}creator") == "文档工坊示例组"
        assert metadata.findtext(f"{dc}language") == "zh-CN"
        nav_item = next(
            item
            for item in manifest.values()
            if "nav" in item.get("properties", "").split()
        )
        nav_path = (package_root / unquote(nav_item.get("href"))).as_posix()
        nav = ElementTree.fromstring(archive.read(nav_path))
        nav_labels = [
            " ".join(link.itertext()).strip()
            for link in nav.findall(".//xhtml:nav//xhtml:a", NS)
        ]
        expected_navigation = [
            ("山海之间的离线手册", "index.xhtml"),
            ("出发前整理资料", "chapters/prepare.xhtml"),
            ("在没有网络的地方阅读", "chapters/read-offline.xhtml"),
        ]
        positions = [nav_labels.index(label) for label, _ in expected_navigation]
        assert positions == sorted(positions), (
            f"navigation is missing expected chapter order: {nav_labels}"
        )
        nav_links = nav.findall(".//xhtml:nav//xhtml:a", NS)
        for label, expected_target in expected_navigation:
            link = next(
                link for link in nav_links if " ".join(link.itertext()).strip() == label
            )
            target = urlsplit(link.get("href"))
            target_path = posixpath.normpath(
                (PurePosixPath(nav_path).parent / unquote(target.path)).as_posix()
            )
            assert target_path == (package_root / expected_target).as_posix(), (
                f"navigation entry {label!r} points to {target_path!r}, "
                f"expected {expected_target!r}"
            )
        expected_chapters = [
            (package_root / "index.xhtml").as_posix(),
            (package_root / "chapters/prepare.xhtml").as_posix(),
            (package_root / "chapters/read-offline.xhtml").as_posix(),
        ]
        for link in nav.findall(".//xhtml:nav//xhtml:a", NS):
            target = urlsplit(link.get("href"))
            target_path = posixpath.normpath(
                (PurePosixPath(nav_path).parent / unquote(target.path)).as_posix()
            )
            assert target_path in names, (
                f"navigation target is missing: {link.get('href')!r}"
            )
            if target.fragment:
                target_document = ElementTree.fromstring(archive.read(target_path))
                target_ids = {
                    element.get("id") for element in target_document.iter()
                }
                assert unquote(target.fragment) in target_ids, (
                    f"navigation fragment is missing: {link.get('href')!r}"
                )

        spine_ids = [
            item.get("idref") for item in package.findall("opf:spine/opf:itemref", NS)
        ]
        chapters = [
            (package_root / unquote(manifest[ident].get("href"))).as_posix()
            for ident in spine_ids
            if ident in manifest
            and manifest[ident].get("media-type") == "application/xhtml+xml"
            and ident != nav_item.get("id")
        ]
        assert chapters, "EPUB spine has no readable chapters"
        assert chapters == expected_chapters, (
            f"EPUB spine order differs from the example: {chapters}"
        )

        image_count = 0
        link_count = 0
        parsed_chapters = {
            chapter_path: ElementTree.fromstring(archive.read(chapter_path))
            for chapter_path in chapters
        }
        code_text = "\n".join(
            " ".join("".join(block.itertext()).split())
            for document in parsed_chapters.values()
            for block in document.findall(".//xhtml:pre", NS)
        )
        assert "uv run doc-forge epub" in code_text, (
            "example EPUB is missing the expected CLI code block"
        )
        for chapter_path in chapters:
            document = parsed_chapters[chapter_path]
            chapter_dir = PurePosixPath(chapter_path).parent
            for image in document.findall(".//xhtml:img", NS):
                target = image.get("src")
                assert target, f"image in {chapter_path} has no source"
                parsed_target = urlsplit(target)
                if parsed_target.scheme or parsed_target.netloc:
                    continue
                asset_path = posixpath.normpath(
                    (chapter_dir / unquote(parsed_target.path)).as_posix()
                )
                assert asset_path in names, (
                    f"image reference {target!r} is missing from the EPUB"
                )
                image_count += 1
            for link in document.findall(".//xhtml:a[@href]", NS):
                target = urlsplit(link.get("href"))
                if target.scheme or target.netloc:
                    continue
                link_count += 1
                if target.path:
                    target_path = posixpath.normpath(
                        (chapter_dir / unquote(target.path)).as_posix()
                    )
                    assert target_path in names, (
                        f"chapter link {target.geturl()!r} is missing"
                    )
                    if target.fragment and target_path in parsed_chapters:
                        ids = {
                            element.get("id")
                            for element in parsed_chapters[target_path].iter()
                        }
                        assert unquote(target.fragment) in ids, (
                            f"chapter link target is missing: {target.geturl()}"
                        )
        assert image_count, "example EPUB contains no local images"
        assert link_count, "example EPUB contains no internal links"
        assert any(path.endswith("assets/coastal-trail.svg") for path in names), (
            "illustration is not bundled"
        )
        return chapters, nav_labels[0]


def open_chapter(chapter: Path, expected_title: str) -> None:
    """Render an extracted chapter in headless Chromium when available."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        if not webbrowser.open(chapter.as_uri()):
            raise RuntimeError(
                "No browser opener is available; install the test extra and Chromium, or open "
                f"{chapter} manually"
            )
        print(f"Opened extracted chapter in the system browser: {chapter}")
        return

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(
                headless=True, args=["--allow-file-access-from-files"]
            )
        except Exception as error:
            if webbrowser.open(chapter.as_uri()):
                print(f"Opened extracted chapter in the system browser: {chapter}")
                return
            raise RuntimeError(
                "Chromium is unavailable. Run `uv run playwright install chromium` "
                "or open the extracted chapter manually."
            ) from error
        try:
            page = browser.new_page()
            page.goto(chapter.as_uri())
            body = page.locator("body").inner_text()
            assert expected_title in body, (
                "browser did not render the extracted chapter"
            )
            page.locator("img").first.wait_for(state="visible", timeout=5000)
            page.wait_for_function(
                "image => image.complete && image.naturalWidth > 0",
                arg=page.locator("img").first.element_handle(),
                timeout=5000,
            )
        finally:
            browser.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, default=Path("examples/epub_export/book")
    )
    args = parser.parse_args()
    source = args.source.resolve()
    if not source.is_dir():
        parser.error(f"handbook folder does not exist: {source}")

    with tempfile.TemporaryDirectory(prefix="doc-forge-epub-smoke-") as temporary:
        root = Path(temporary)
        epub_path = root / "trail-guide.epub"
        result = subprocess.run(
            ["doc-forge", "epub", str(source), "--out", str(epub_path)],
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode:
            raise RuntimeError(result.stderr or result.stdout)
        print(result.stdout, end="")
        chapters, title = check_epub(epub_path)
        extracted = root / "extracted"
        with zipfile.ZipFile(epub_path) as archive:
            archive.extractall(extracted)
        chapter_path = extracted / chapters[0]
        open_chapter(chapter_path, title)
        print(
            f"EPUB smoke passed: {len(chapters)} chapters, contents, links, image, browser render"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
