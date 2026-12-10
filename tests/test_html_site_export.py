from __future__ import annotations

import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit


class _PageReferences(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []
        self.images: list[str] = []
        self.ids: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a" and attributes.get("href"):
            self.hrefs.append(attributes["href"])
        if tag == "img" and attributes.get("src"):
            self.images.append(attributes["src"])
        if attributes.get("id"):
            self.ids.add(attributes["id"])


def _read_references(page: Path) -> _PageReferences:
    parser = _PageReferences()
    parser.feed(page.read_text(encoding="utf-8"))
    return parser


def _run_html_site(source: Path, output: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "html-site", str(source), "--out", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )


def test_html_site_cli_builds_offline_document_navigation_and_assets(tmp_path: Path) -> None:
    source = tmp_path / "文档"
    (source / "guides").mkdir(parents=True)
    (source / "assets").mkdir()
    (source / "index.md").write_text(
        "# 离线阅读指南\n\n## 概览\n\n"
        "请看[安装说明](guides/install.md#prepare)。\n\n"
        "![路线图](assets/路线图.svg)\n\n"
        "```python\nprint('ready')\n```\n",
        encoding="utf-8",
    )
    (source / "guides" / "install.md").write_text(
        "# 安装说明\n\n## Prepare\n\n"
        "安装完成后[返回首页](../index.md#离线阅读指南)。\n",
        encoding="utf-8",
    )
    (source / "assets" / "路线图.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><title>路线图</title></svg>\n',
        encoding="utf-8",
    )
    output = tmp_path / "离线站点"

    result = _run_html_site(source, output)

    assert result.returncode == 0, result.stderr
    home_path = output / "index.html"
    guide_path = output / "guides" / "install.html"
    assert home_path.is_file() and guide_path.is_file()
    home = home_path.read_text(encoding="utf-8")
    assert 'lang="zh-CN"' in home
    assert "print" in home and "ready" in home and "codehilite" in home
    assert "<h1" in home and "<h2" in home

    home_refs = _read_references(home_path)
    assert "guides/install.html" in home_refs.hrefs
    assert "guides/install.html#prepare" in home_refs.hrefs
    assert len(home_refs.images) == 1
    image_path = output / unquote(urlsplit(home_refs.images[0]).path)
    assert image_path.is_file()

    guide_refs = _read_references(guide_path)
    assert "prepare" in guide_refs.ids
    assert any(
        urlsplit(href).path == "../index.html"
        and unquote(urlsplit(href).fragment) == "离线阅读指南"
        for href in guide_refs.hrefs
    )


def test_html_site_cli_accepts_a_single_markdown_file(tmp_path: Path) -> None:
    source = tmp_path / "单篇.md"
    (tmp_path / "章节").mkdir()
    (tmp_path / "assets").mkdir()
    source.write_text(
        "# 单篇阅读\n\n离线内容，请看[附录](章节/附录.md#附加说明)。\n\n"
        "![阅读路线](assets/路线.svg)\n",
        encoding="utf-8",
    )
    (tmp_path / "章节" / "附录.md").write_text(
        "# 附录\n\n## 附加说明\n\n相关资料。\n", encoding="utf-8"
    )
    (tmp_path / "assets" / "路线.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><title>路线</title></svg>\n',
        encoding="utf-8",
    )
    output = tmp_path / "单篇站点"

    result = _run_html_site(source, output)

    assert result.returncode == 0, result.stderr
    assert (output / "index.html").is_file()
    page = output / "单篇.html"
    assert page.is_file()
    assert "单篇阅读" in page.read_text(encoding="utf-8")
    appendix = output / "章节" / "附录.html"
    assert appendix.is_file()
    appendix_refs = _read_references(appendix)
    assert "附加说明" in appendix_refs.ids

    page_refs = _read_references(page)
    appendix_link = next(
        href for href in page_refs.hrefs if unquote(urlsplit(href).fragment) == "附加说明"
    )
    assert unquote(urlsplit(appendix_link).path) == "章节/附录.html"
    assert len(page_refs.images) == 1
    image_path = output / unquote(urlsplit(page_refs.images[0]).path)
    assert image_path.is_file()


def test_html_site_does_not_overwrite_single_markdown_source(tmp_path: Path) -> None:
    source = tmp_path / "不能覆盖.md"
    source.write_text("# 保留源文件\n", encoding="utf-8")

    result = _run_html_site(source, source)

    assert result.returncode != 0
    assert "输出目录不能覆盖 Markdown 源目录" in result.stderr
    assert source.read_text(encoding="utf-8") == "# 保留源文件\n"


def test_html_site_uses_readme_as_home_when_index_is_missing(tmp_path: Path) -> None:
    source = tmp_path / "文档"
    source.mkdir()
    (source / "a-notes.md").write_text("# 其他文档\n", encoding="utf-8")
    (source / "README.md").write_text("# 阅读首页\n", encoding="utf-8")
    output = tmp_path / "离线站点"

    result = _run_html_site(source, output)

    assert result.returncode == 0, result.stderr
    assert "README.html" in _read_references(output / "index.html").hrefs
