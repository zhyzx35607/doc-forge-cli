from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

from doc_forge.site_export import export_site


class _References(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: list[tuple[str, str]] = []
        self.images: list[str] = []
        self.stylesheets: list[str] = []
        self._anchor_href: str | None = None
        self._anchor_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a" and attributes.get("href"):
            self._anchor_href = attributes["href"]
            self._anchor_text = []
        elif tag == "img" and attributes.get("src"):
            self.images.append(attributes["src"])
        elif tag == "link" and attributes.get("rel") == "stylesheet" and attributes.get("href"):
            self.stylesheets.append(attributes["href"])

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


def test_export_site_keeps_root_and_nested_readme_pages_with_generated_home(tmp_path: Path) -> None:
    source = tmp_path / "中文 手册"
    (source / "章节 资料").mkdir(parents=True)
    root = source / "README.md"
    nested = source / "章节 资料" / "README.md"
    root.write_text(
        "# 手册说明\n\n[章节](<章节%20资料/README.md?view=full#开始阅读>)\n\n"
        "[章节目录](<章节%20资料/>)\n",
        encoding="utf-8",
    )
    nested.write_text(
        "# 开始阅读\n\n[返回说明](../README.md#手册说明)\n\n[返回目录](../)\n",
        encoding="utf-8",
    )
    original = {path.relative_to(source): path.read_bytes() for path in source.rglob("*") if path.is_file()}
    output = tmp_path / "离线站点"

    home = export_site(source, output)

    root_output = output / "README.html"
    nested_output = output / "章节 资料" / "README.html"
    assert home == output / "index.html"
    assert home.is_file() and root_output.is_file() and nested_output.is_file()
    home_refs = _references(home)
    assert {root_output.resolve(), nested_output.resolve()} <= {
        _local_target(home, href) for href, _ in home_refs.anchors
    }
    root_refs = _references(root_output)
    chapter_link = next(href for href, text in root_refs.anchors if text == "章节")
    assert _local_target(root_output, chapter_link) == nested_output.resolve()
    assert urlsplit(chapter_link).query == "view=full"
    assert unquote(urlsplit(chapter_link).fragment) == "开始阅读"
    directory_link = next(href for href, text in root_refs.anchors if text == "章节目录")
    assert _local_target(root_output, directory_link) == nested_output.resolve()
    nested_refs = _references(nested_output)
    for label in ("返回说明", "返回目录"):
        href = next(href for href, text in nested_refs.anchors if text == label)
        assert _local_target(nested_output, href) == root_output.resolve()
    assert original == {path.relative_to(source): path.read_bytes() for path in source.rglob("*") if path.is_file()}


@pytest.mark.parametrize(
    ("markdown_path", "asset_path"),
    [
        ("README.md", "index.html"),
        ("index.mdown", "index.html"),
        ("README.md", "README.html"),
        ("章节/README.markdown", "章节/README.html"),
        ("README.md", "README.html/附件.txt"),
        ("README.md", "INDEX.HTML"),
    ],
)
def test_export_site_rejects_output_collisions_before_replacing_existing_site(
    tmp_path: Path, markdown_path: str, asset_path: str
) -> None:
    source = tmp_path / "文档"
    markdown_file = source / markdown_path
    markdown_file.parent.mkdir(parents=True)
    markdown_file.write_text("# 原始文档\n", encoding="utf-8")
    asset = source / asset_path
    asset.parent.mkdir(parents=True, exist_ok=True)
    asset.write_bytes(b"original resource")
    output = tmp_path / "站点"
    output.mkdir()
    previous_site = output / "保留.txt"
    previous_site.write_text("原站点", encoding="utf-8")

    with pytest.raises(ValueError, match="站点输出路径冲突"):
        export_site(source, output)

    assert previous_site.read_text(encoding="utf-8") == "原站点"
    assert list(output.iterdir()) == [previous_site]
    assert markdown_file.read_text(encoding="utf-8") == "# 原始文档\n"
    assert asset.read_bytes() == b"original resource"


def test_export_site_rejects_duplicate_markdown_outputs(tmp_path: Path) -> None:
    source = tmp_path / "文档"
    source.mkdir()
    (source / "index.md").write_text("# 第一篇\n", encoding="utf-8")
    (source / "INDEX.markdown").write_text("# 第二篇\n", encoding="utf-8")
    output = tmp_path / "站点"

    with pytest.raises(ValueError, match="站点输出路径冲突"):
        export_site(source, output)

    assert not output.exists()


@pytest.mark.parametrize("output_kind", ["source", "nested", "ancestor", "file", "parent_file", "symlink"])
def test_export_site_rejects_unsafe_output_paths(tmp_path: Path, output_kind: str) -> None:
    source = tmp_path / "文档"
    source.mkdir()
    document = source / "README.md"
    document.write_text("# 保留原文\n", encoding="utf-8")
    existing_file = tmp_path / "已有文件"
    existing_file.write_text("保留文件", encoding="utf-8")
    existing_directory = tmp_path / "已有站点"
    existing_directory.mkdir()
    existing_content = existing_directory / "保留文件"
    existing_content.write_text("保留内容", encoding="utf-8")
    output_symlink = tmp_path / "站点链接"
    output_symlink.symlink_to(existing_directory, target_is_directory=True)
    outputs = {
        "source": source,
        "nested": source / "站点",
        "ancestor": tmp_path,
        "file": existing_file,
        "parent_file": existing_file / "站点",
        "symlink": output_symlink,
    }

    with pytest.raises(ValueError, match="输出"):
        export_site(source, outputs[output_kind])

    assert document.read_text(encoding="utf-8") == "# 保留原文\n"
    assert existing_file.read_text(encoding="utf-8") == "保留文件"
    assert existing_content.read_text(encoding="utf-8") == "保留内容"
    assert output_symlink.is_symlink()


@pytest.mark.parametrize("source_kind", ["missing", "file", "empty"])
def test_export_site_reports_invalid_sources_in_chinese(tmp_path: Path, source_kind: str) -> None:
    source = tmp_path / "中文输入"
    expected_error = "不存在"
    if source_kind == "file":
        source.write_text("# 文档\n", encoding="utf-8")
        expected_error = "不是目录"
    elif source_kind == "empty":
        source.mkdir()
        expected_error = "未找到 Markdown 文件"
    output = tmp_path / "站点"

    with pytest.raises(ValueError, match=expected_error) as caught:
        export_site(source, output)

    assert str(source) in str(caught.value)
    assert not output.exists()


@pytest.mark.parametrize("resource_path", ["_docforge", "_docforge/site.css", "_docforge/site.css/附件.txt"])
def test_export_site_preserves_resources_colliding_with_stylesheet(tmp_path: Path, resource_path: str) -> None:
    source = tmp_path / "文档"
    source.mkdir()
    (source / "README.md").write_text("# 阅读文档\n", encoding="utf-8")
    resource = source / resource_path
    resource.parent.mkdir(parents=True, exist_ok=True)
    resource.write_bytes(b"original stylesheet resource")
    output = tmp_path / "站点"

    export_site(source, output)

    assert (output / resource_path).read_bytes() == resource.read_bytes()
    for page in (output / "index.html", output / "README.html"):
        stylesheets = _references(page).stylesheets
        assert len(stylesheets) == 1
        stylesheet = _local_target(page, stylesheets[0])
        assert stylesheet is not None and stylesheet.is_file()
        assert stylesheet.read_text(encoding="utf-8").startswith("*{box-sizing:border-box}")


def test_export_site_reports_broken_local_links_in_chinese(tmp_path: Path) -> None:
    source = tmp_path / "文档"
    source.mkdir()
    (source / "README.md").write_text("# 阅读文档\n\n[缺失章节](缺失.md)\n", encoding="utf-8")

    with pytest.warns(UserWarning, match="本地链接无效") as caught:
        export_site(source, tmp_path / "站点")

    assert "README.md" in str(caught[0].message)
    assert "缺失.md" in unquote(str(caught[0].message))
