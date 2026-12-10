from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from doc_forge.site_export import export_site


class _References(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: list[tuple[str, str]] = []
        self.images: list[str] = []
        self._anchor_href: str | None = None
        self._anchor_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a" and attributes.get("href"):
            self._anchor_href = attributes["href"]
            self._anchor_text = []
        elif tag == "img" and attributes.get("src"):
            self.images.append(attributes["src"])

    def handle_data(self, data: str) -> None:
        if self._anchor_href is not None:
            self._anchor_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._anchor_href is not None:
            self.anchors.append((self._anchor_href, " ".join("".join(self._anchor_text).split())))
            self._anchor_href = None
            self._anchor_text = []


def _references(page: Path) -> _References:
    refs = _References()
    refs.feed(page.read_text(encoding="utf-8"))
    return refs


def _local_target(page: Path, href: str) -> Path | None:
    parsed = urlsplit(href)
    if parsed.scheme or parsed.netloc or not parsed.path:
        return None
    return (page.parent / unquote(parsed.path)).resolve()


def _navigation_target(refs: _References, label: str) -> str:
    matches = [href for href, text in refs.anchors if label in text]
    assert matches, f"missing {label!r} navigation link"
    return matches[-1]


def test_export_site_builds_folder_navigation_and_offline_links(tmp_path: Path) -> None:
    source = tmp_path / "手册"
    (source / "guides").mkdir(parents=True)
    (source / "assets").mkdir()
    (source / "index.markdown").write_text(
        "# 手册首页\n\n请读[第一章](guides/01-start.md)，并查看图片。\n\n"
        "![路线图](assets/路线图.svg)\n",
        encoding="utf-8",
    )
    (source / "guides" / "01-start.md").write_text(
        "# 第一章\n\n本章介绍准备工作。\n",
        encoding="utf-8",
    )
    (source / "guides" / "02-next.md").write_text(
        "# 第二章\n\n后续内容，请[返回首页](../index.markdown#手册首页)。\n",
        encoding="utf-8",
    )
    (source / "assets" / "路线图.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><title>路线图</title></svg>\n',
        encoding="utf-8",
    )
    output = tmp_path / "离线站点"

    entry = export_site(source, output)

    assert entry == output / "index.html"
    home = _references(entry)
    first_path = output / "guides" / "01-start.html"
    second_path = output / "guides" / "02-next.html"
    assert first_path.is_file() and second_path.is_file()
    assert any("guides/01-start.html" in href for href, _ in home.anchors)
    assert "第一章" in first_path.read_text(encoding="utf-8")
    assert "第二章" in second_path.read_text(encoding="utf-8")

    first = _references(first_path)
    second = _references(second_path)
    first_next = _navigation_target(first, "下一篇")
    second_previous = _navigation_target(second, "上一篇")
    assert _local_target(first_path, first_next) == second_path.resolve()
    assert _local_target(second_path, second_previous) == first_path.resolve()
    assert _local_target(first_path, _navigation_target(first, "首页")) == entry.resolve()
    home_link = next(
        href for href, _ in second.anchors
        if unquote(urlsplit(href).fragment) == "手册首页"
    )
    assert _local_target(second_path, home_link) == entry.resolve()
    assert unquote(urlsplit(home_link).fragment) == "手册首页"

    assert len(home.images) == 1
    image_path = _local_target(entry, home.images[0])
    assert image_path is not None and image_path.is_file()
    assert "路线图" in image_path.read_text(encoding="utf-8")

    # Every generated local page, navigation, Markdown link, and image points
    # to a file that can be served directly from the exported directory.
    for page in output.rglob("*.html"):
        refs = _references(page)
        for href, _ in refs.anchors:
            target = _local_target(page, href)
            assert target is None or target.is_file(), f"broken link in {page}: {href}"
        for src in refs.images:
            target = _local_target(page, src)
            assert target is not None and target.is_file(), f"broken image in {page}: {src}"
