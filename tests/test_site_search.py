from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from doc_forge.site_export import export_site


class _SiteReferences(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: list[tuple[str, str, str | None]] = []
        self.scripts: list[str] = []
        self.stylesheets: list[str] = []
        self.ids: set[str] = set()
        self.inputs: set[str] = set()
        self._anchor_href: str | None = None
        self._anchor_rel: str | None = None
        self._anchor_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if attributes.get("id"):
            self.ids.add(attributes["id"])
        if tag == "input" and attributes.get("id"):
            self.inputs.add(attributes["id"])
        if tag == "a" and attributes.get("href"):
            self._anchor_href = attributes["href"]
            self._anchor_rel = attributes.get("rel")
            self._anchor_text = []
        elif tag == "script" and attributes.get("src"):
            self.scripts.append(attributes["src"])
        elif tag == "link" and attributes.get("rel") == "stylesheet" and attributes.get("href"):
            self.stylesheets.append(attributes["href"])

    def handle_data(self, data: str) -> None:
        if self._anchor_href is not None:
            self._anchor_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._anchor_href is not None:
            text = " ".join("".join(self._anchor_text).split())
            self.anchors.append((self._anchor_href, text, self._anchor_rel))
            self._anchor_href = None
            self._anchor_rel = None
            self._anchor_text = []


def _references(page: Path) -> _SiteReferences:
    refs = _SiteReferences()
    refs.feed(page.read_text(encoding="utf-8"))
    return refs


def _local_target(root: Path, base: Path, href: str) -> Path | None:
    parsed = urlsplit(href)
    if parsed.scheme or parsed.netloc or not parsed.path:
        return None
    target = (base.parent / unquote(parsed.path)).resolve()
    if root.resolve() not in target.parents and target != root.resolve():
        return None
    return target


def test_site_export_adds_local_search_without_changing_navigation_or_page_links(
    tmp_path: Path,
) -> None:
    source = tmp_path / "中文文档"
    (source / "docs" / "进阶").mkdir(parents=True)
    (source / "index.md").write_text(
        "# 文档首页标题\n\n首页可检索正文标识，请阅读[部署指南](docs/进阶/部署指南.md#准备就绪)。\n",
        encoding="utf-8",
    )
    (source / "docs" / "进阶" / "部署指南.md").write_text(
        "# 部署指南标题\n\n## 准备就绪\n\n嵌套页面可检索正文标识。\n\n"
        "请[返回首页](../../index.md#文档首页标题)。\n",
        encoding="utf-8",
    )
    output = tmp_path / "离线站点"

    export_site(source, output)

    home = output / "index.html"
    guide = output / "docs" / "进阶" / "部署指南.html"
    assert home.is_file() and guide.is_file()

    home_refs = _references(home)
    guide_refs = _references(guide)
    referenced_scripts: set[Path] = set()
    for page, refs in ((home, home_refs), (guide, guide_refs)):
        assert "site-search" in refs.inputs
        assert "search-results" in refs.ids
        assert refs.scripts
        for script in refs.scripts:
            target = _local_target(output, page, script)
            assert target is not None and target.is_file(), f"missing local script: {script}"
            referenced_scripts.add(target)

    search_data_files = [
        path
        for path in output.rglob("*.js")
        if re.search(
            r"^\s*window\.DOC_FORGE_SEARCH\s*=\s*\{",
            path.read_text(encoding="utf-8"),
            re.M,
        )
    ]
    assert len(search_data_files) == 1
    assert search_data_files[0].resolve() in referenced_scripts
    search_script = search_data_files[0].read_text(encoding="utf-8")
    payload = re.search(r"window\.DOC_FORGE_SEARCH\s*=\s*(\{.*\});?\s*$", search_script, re.S)
    assert payload, search_script
    pages = json.loads(payload.group(1))["pages"]

    home_entry = next(page for page in pages if page["title"] == "文档首页标题")
    guide_entry = next(page for page in pages if page["title"] == "部署指南标题")
    assert any("首页可检索正文标识" in section["text"] for section in home_entry["sections"])
    assert any("嵌套页面可检索正文标识" in section["text"] for section in guide_entry["sections"])
    assert any("准备就绪" in section["text"] for section in guide_entry["sections"])
    guide_path = quote("docs/进阶/部署指南.html", safe="/@:+-._~")
    assert guide_entry["path"] == guide_path
    assert (output / unquote(urlsplit(guide_entry["path"]).path)).resolve() == guide.resolve()

    home_page_link = next(
        href for href, text, _ in home_refs.anchors if text == "部署指南"
    )
    assert _local_target(output, home, home_page_link) == guide.resolve()
    assert unquote(urlsplit(home_page_link).fragment) == "准备就绪"
    guide_page_link = next(
        href for href, text, _ in guide_refs.anchors if text == "返回首页"
    )
    assert _local_target(output, guide, guide_page_link) == home.resolve()
    assert unquote(urlsplit(guide_page_link).fragment) == "文档首页标题"

    next_link = next(href for href, _, rel in home_refs.anchors if rel == "next")
    previous_link = next(href for href, _, rel in guide_refs.anchors if rel == "prev")
    assert _local_target(output, home, next_link) == guide.resolve()
    assert _local_target(output, guide, previous_link) == home.resolve()
