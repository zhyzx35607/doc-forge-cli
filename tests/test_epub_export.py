from __future__ import annotations

import subprocess
import sys
import zipfile
from posixpath import normpath
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree


def test_epub_exports_ordered_chapters_with_images_code_and_local_links(
    tmp_path: Path,
) -> None:
    source = tmp_path / "handbook"
    (source / "chapters").mkdir(parents=True)
    (source / "assets").mkdir()
    (source / "doc-forge.toml").write_text(
        'title = "示例手册"\nauthor = "林溪"\n'
        'language = "zh-CN"\n'
        'nav_order = ["chapters/setup.md", "index.md"]\n',
        encoding="utf-8",
    )
    (source / "index.md").write_text(
        "# 使用指南\n\n请先阅读[安装章节](chapters/setup.md#安装)，"
        "也可以[回到首页](index.md#使用指南)，"
        "也可访问[在线资料](https://example.org/guide)。\n",
        encoding="utf-8",
    )
    (source / "chapters" / "setup.md").write_text(
        "# 快速上手\n\n## 安装\n\n![路线图](../assets/map.svg)\n\n"
        "### 验证环境\n\n- 检查设备\n- 保存资料\n\n"
        "1. 安装工具\n2. 导出文档\n\n"
        "```python\nprint('准备就绪')\n```\n\n<iframe src=\"https://example.org/map\"></iframe>\n",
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
            sys.executable,
            "-m",
            "doc_forge.cli",
            "电子书",
            str(source),
            "--output",
            str(output),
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
        assert "安装" in nav and "使用指南" in nav
        xhtml = "{http://www.w3.org/1999/xhtml}"
        navigation = ElementTree.fromstring(nav)
        install = next(
            item for item in navigation.iter(f"{xhtml}li")
            if item.find(f"{xhtml}a") is not None
            and item.find(f"{xhtml}a").text == "安装"
        )
        assert install.find(f"{xhtml}ol/{xhtml}li/{xhtml}a").text == "验证环境"

        package_path = next(name for name in names if name.endswith(".opf"))
        package = ElementTree.fromstring(epub.read(package_path))
        opf = "{http://www.idpf.org/2007/opf}"
        dc = "{http://purl.org/dc/elements/1.1/}"
        assert package.find(f"{opf}metadata/{dc}title").text == "示例手册"
        assert package.find(f"{opf}metadata/{dc}creator").text == "林溪"
        assert package.find(f"{opf}metadata/{dc}language").text == "zh-CN"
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
        index_links = [
            urlsplit(link.get("href"))
            for link in ElementTree.fromstring(index).iter()
            if link.tag.endswith("}a") and link.get("href")
        ]
        assert any(
            target.path == "chapters/setup.xhtml" and unquote(target.fragment) == "安装"
            for target in index_links
        )
        assert any(
            target.path == "index.xhtml" and unquote(target.fragment) == "使用指南"
            for target in index_links
        )
        assert 'href="https://example.org/guide"' in index
        assert 'id="安装"' in setup
        assert 'src="../assets/map.svg"' in setup
        assert 'class="codehilite"' in setup
        assert "快速上手" in setup and "print" in setup and "准备就绪" in setup
        assert "此 EPUB 无法显示交互式内容" in setup
        assert "OEBPS/assets/map.svg" in names
        setup_document = ElementTree.fromstring(setup)
        assert setup_document.find(f".//{xhtml}h3").text.startswith("验证环境")
        assert len(setup_document.findall(f".//{xhtml}ul/{xhtml}li")) == 2
        assert len(setup_document.findall(f".//{xhtml}ol/{xhtml}li")) == 2


def test_epub_encodes_unicode_resource_uris_and_omits_generated_redirect(
    tmp_path: Path,
) -> None:
    source = tmp_path / "示例 手册"
    chapters = source / "章节"
    chapters.mkdir(parents=True)
    assets = source / "图片 空间"
    assets.mkdir()
    (chapters / "第一 章.md").write_text(
        "# 第一章\n\n[继续阅读](<第二 章.md#继续>)\n\n"
        "![路线图](<../图片 空间/路线 图.svg>)\n",
        encoding="utf-8",
    )
    (chapters / "第二 章.md").write_text("# 第二章\n\n## 继续\n", encoding="utf-8")
    (assets / "路线 图.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
        '<circle cx="8" cy="8" r="6"/></svg>',
        encoding="utf-8",
    )
    output = tmp_path / "输出" / "阅读手册.epub"

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "epub",
            str(source),
            "--output",
            str(output),
            "--title",
            "离线阅读",
            "--author",
            "文档团队",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    with zipfile.ZipFile(output) as epub:
        names = epub.namelist()
        assert "OEBPS/index.html" not in names
        assert "OEBPS/章节/第一 章.xhtml" in names
        assert "OEBPS/章节/第二 章.xhtml" in names
        assert "OEBPS/图片 空间/路线 图.svg" in names

        package_path = next(name for name in names if name.endswith(".opf"))
        package = ElementTree.fromstring(epub.read(package_path))
        opf = "{http://www.idpf.org/2007/opf}"
        manifest_hrefs = [
            item.get("href")
            for item in package.findall(f"{opf}manifest/{opf}item")
        ]
        assert all(href and href.isascii() for href in manifest_hrefs)
        assert {
            unquote(href) for href in manifest_hrefs if href is not None
        } >= {
            "章节/第一 章.xhtml",
            "章节/第二 章.xhtml",
            "图片 空间/路线 图.svg",
        }
        for href in manifest_hrefs:
            assert href is not None
            assert f"OEBPS/{unquote(href)}" in names

        nav_path = next(name for name in names if name.endswith("nav.xhtml"))
        nav = ElementTree.fromstring(epub.read(nav_path))
        nav_hrefs = [
            element.get("href")
            for element in nav.iter()
            if element.tag.endswith("}a") and element.get("href")
        ]
        assert any(
            unquote(urlsplit(href).path) == "章节/第一 章.xhtml"
            and "%" in urlsplit(href).path
            for href in nav_hrefs
        )

        first_chapter = ElementTree.fromstring(epub.read("OEBPS/章节/第一 章.xhtml"))
        local_links = [
            urlsplit(element.get("href"))
            for element in first_chapter.iter()
            if element.tag.endswith("}a") and element.get("href")
        ]
        assert any(
            unquote(link.path) == "第二 章.xhtml"
            and unquote(link.fragment) == "继续"
            and "%" in link.path
            for link in local_links
        )
        image = next(
            element
            for element in first_chapter.iter()
            if element.tag.endswith("}img")
        )
        image_uri = urlsplit(image.get("src"))
        assert unquote(image_uri.path) == "../图片 空间/路线 图.svg"
        assert "%" in image_uri.path


def test_epub_exports_single_markdown_with_chinese_toc_image_and_code(
    tmp_path: Path,
) -> None:
    (tmp_path / "手册").mkdir()
    (tmp_path / "assets").mkdir()
    source = tmp_path / "手册" / "离线阅读指南.md"
    (tmp_path / "assets" / "路线图.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
        '<circle cx="8" cy="8" r="6"/></svg>',
        encoding="utf-8",
    )
    source.write_text(
        "```python\n# 这只是代码注释，不是书名\n```\n\n"
        "# 山野离线阅读指南\n\n"
        "## 出发前准备\n\n检查地图和设备，再开始路线规划。\n\n"
        "![路线图](../assets/路线图.svg)\n\n"
        "## 记录路线\n\n```python\nprint('一路平安')\n```\n",
        encoding="utf-8",
    )
    output = tmp_path / "导出" / "山野指南.epub"

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "epub",
            str(source),
            "--output",
            str(output),
            "--author",
            "林溪",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "已生成 EPUB 电子书" in result.stdout
    opf_ns = "{http://www.idpf.org/2007/opf}"
    dc_ns = "{http://purl.org/dc/elements/1.1/}"
    xhtml_ns = "{http://www.w3.org/1999/xhtml}"
    with zipfile.ZipFile(output) as epub:
        names = epub.namelist()
        assert names[0] == "mimetype"
        assert epub.read("mimetype") == b"application/epub+zip"
        package_path = next(name for name in names if name.endswith(".opf"))
        package = ElementTree.fromstring(epub.read(package_path))
        assert package.find(f"{opf_ns}metadata/{dc_ns}title").text == "山野离线阅读指南"
        assert package.find(f"{opf_ns}metadata/{dc_ns}creator").text == "林溪"
        manifest = {
            item.get("id"): item
            for item in package.findall(f"{opf_ns}manifest/{opf_ns}item")
        }
        nav = next(item for item in manifest.values() if item.get("properties") == "nav")
        nav_path = str(Path(package_path).parent / unquote(nav.get("href")))
        navigation = ElementTree.fromstring(epub.read(nav_path))
        nav_text = " ".join(navigation.itertext())
        assert "山野离线阅读指南" in nav_text
        assert "出发前准备" in nav_text and "记录路线" in nav_text

        chapter_paths = [
            str(
                Path(package_path).parent
                / unquote(manifest[item.get("idref")].get("href"))
            )
            for item in package.findall(f"{opf_ns}spine/{opf_ns}itemref")
        ]
        assert len(chapter_paths) == 1
        chapter = ElementTree.fromstring(epub.read(chapter_paths[0]))
        chapter_text = " ".join(chapter.itertext())
        assert "检查地图和设备" in chapter_text
        assert "print" in chapter_text and "一路平安" in chapter_text
        image = chapter.find(f".//{xhtml_ns}img")
        assert image is not None and image.get("src")
        image_path = normpath(
            (Path(chapter_paths[0]).parent / unquote(image.get("src"))).as_posix()
        )
        assert image_path in names


def test_epub_exports_multiple_markdown_files_in_argument_order_with_root_image(
    tmp_path: Path,
) -> None:
    source = tmp_path / "书稿"
    chapters = source / "chapters" / "deep"
    chapters.mkdir(parents=True)
    (source / "assets").mkdir()
    (source / "doc-forge.toml").write_text('title = "示例书稿"\n', encoding="utf-8")
    (chapters / "second.md").write_text(
        "# 第二章\n\n按命令行顺序排列。[查看第一章](first.md#插图)\n", encoding="utf-8"
    )
    (chapters / "first.md").write_text(
        "# 第一章\n\n## 插图\n\n![路线图](/assets/map.svg)\n", encoding="utf-8"
    )
    (source / "assets" / "map.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
        '<circle cx="8" cy="8" r="6"/></svg>',
        encoding="utf-8",
    )
    output = tmp_path / "多文档手册.epub"

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "电子书",
            str(chapters / "second.md"),
            str(chapters / "first.md"),
            "--title",
            " 多文档手册 ",
            "--author",
            " 文档工坊 ",
            "--output",
            str(output),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "已生成 EPUB 电子书" in result.stdout
    with zipfile.ZipFile(output) as epub:
        names = epub.namelist()
        assert "OEBPS/assets/map.svg" in names
        package_path = next(name for name in names if name.endswith(".opf"))
        package = ElementTree.fromstring(epub.read(package_path))
        opf = "{http://www.idpf.org/2007/opf}"
        dc = "{http://purl.org/dc/elements/1.1/}"
        assert package.find(f"{opf}metadata/{dc}title").text == "多文档手册"
        assert package.find(f"{opf}metadata/{dc}creator").text == "文档工坊"
        manifest = {
            item.get("id"): item
            for item in package.findall(f"{opf}manifest/{opf}item")
        }
        spine_pages = [
            manifest[item.get("idref")].get("href")
            for item in package.findall(f"{opf}spine/{opf}itemref")
        ]
        assert spine_pages == [
            "chapters/deep/second.xhtml",
            "chapters/deep/first.xhtml",
        ]

        nav_path = next(name for name in names if name.endswith("nav.xhtml"))
        navigation = epub.read(nav_path).decode("utf-8")
        assert navigation.index('href="chapters/deep/second.xhtml"') < navigation.index(
            'href="chapters/deep/first.xhtml"'
        )
        second_chapter = ElementTree.fromstring(
            epub.read("OEBPS/chapters/deep/second.xhtml")
        )
        assert any(
            unquote(element.get("href", "")) == "first.xhtml#插图"
            for element in second_chapter.iter()
            if element.tag.endswith("}a")
        )
        first_chapter = ElementTree.fromstring(
            epub.read("OEBPS/chapters/deep/first.xhtml")
        )
        image = next(element for element in first_chapter.iter() if element.tag.endswith("}img"))
        image_path = normpath(
            (Path("OEBPS/chapters/deep") / unquote(image.get("src"))).as_posix()
        )
        assert image_path == "OEBPS/assets/map.svg"
