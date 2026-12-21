from __future__ import annotations

import json
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import pytest


class References(HTMLParser):
    def __init__(self, path: Path) -> None:
        super().__init__()
        self.links: list[str] = []
        self.images: list[str] = []
        self.ids: set[str] = set()
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "a" and values.get("href"):
            self.links.append(values["href"])
        if tag == "img" and values.get("src"):
            self.images.append(values["src"])
        if values.get("id"):
            self.ids.add(values["id"])


@pytest.fixture
def reading_site(tmp_path: Path) -> Path:
    source = tmp_path / "中文资料"
    (source / "guides" / "进阶").mkdir(parents=True)
    (source / "assets").mkdir()
    (source / "index.md").write_text(
        "# 阅读首页\n\n请看[安装指南](guides/安装%20指南.md#安装步骤)。\n", encoding="utf-8"
    )
    (source / "guides" / "安装 指南.md").write_text(
        "# 安装指南\n\n## 安装步骤\n\n离线检索无需网络连接。\n\n"
        "```python\nprint('ready')\n```\n\n![路线图](../assets/路线%20图.svg)\n\n"
        "[返回首页](../index.md#阅读首页)，[发布复查](进阶/复查.md#发布检查)。\n\n"
        "## 安装步骤\n\n再次检查搜索结果。\n", encoding="utf-8"
    )
    (source / "guides" / "进阶" / "复查.md").write_text(
        "# 复查\n\n## 发布检查\n\n确认中文关键词能定位到段落。\n", encoding="utf-8"
    )
    (source / "assets" / "路线 图.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
        '<title>离线路线图</title><circle cx="8" cy="8" r="6"/></svg>', encoding="utf-8"
    )
    output = tmp_path / "离线站点"
    result = subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "site", str(source), "--out", str(output)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return output


def test_site_cli_preserves_nested_links_code_and_local_images(reading_site: Path) -> None:
    home = reading_site / "index.html"
    guide = reading_site / "guides" / "安装 指南.html"
    review = reading_site / "guides" / "进阶" / "复查.html"
    assert home.is_file() and guide.is_file() and review.is_file()
    html = guide.read_text(encoding="utf-8")
    assert 'lang="zh-CN"' in html and "codehilite" in html and "ready" in html
    assert {"安装步骤", "安装步骤-1"} <= References(guide).ids

    for page, target, fragment in [(home, guide, "安装步骤"), (guide, home, "阅读首页"), (guide, review, "发布检查")]:
        matches = [urlsplit(link) for link in References(page).links if unquote(urlsplit(link).fragment) == fragment]
        assert any((page.parent / unquote(link.path)).resolve() == target for link in matches)
        assert fragment in References(target).ids

    images = References(guide).images
    assert len(images) == 1
    assert "离线路线图" in (guide.parent / unquote(urlsplit(images[0]).path)).read_text(encoding="utf-8")


def test_site_chinese_search_index_points_to_real_sections(reading_site: Path) -> None:
    script = (reading_site / "_reading_site" / "search-index.js").read_text(encoding="utf-8")
    index = json.loads(script.partition("=")[2].strip().removesuffix(";"))
    assert len(index["pages"]) == 3
    guide = next(page for page in index["pages"] if page["title"] == "安装指南")
    assert guide["path"] == quote("guides/安装 指南.html", safe="/@:+-._~")
    section = next(item for item in guide["sections"] if "离线检索无需网络连接" in item["text"])
    assert section["id"] == "安装步骤"
    assert "ready" in section["text"]
    for page in index["pages"]:
        ids = References(reading_site / unquote(page["path"])).ids
        assert all(section["id"] in ids for section in page["sections"])


@pytest.mark.parametrize("heading", ["", "# 正文\n\n"])
@pytest.mark.parametrize(
    ("command", "static_directory"),
    [(["site"], "_reading_site"), (["site", "build"], "_offline_site")],
    ids=["reading-site", "offline-site"],
)
def test_site_search_includes_preamble_and_code(
    tmp_path: Path, heading: str, command: list[str], static_directory: str
) -> None:
    source = tmp_path / "资料"
    source.mkdir()
    filename = "中文 资料#50%?&.md"
    (source / filename).write_text(
        "开篇说明\n\n" + heading + "正文之前\n\n```text\n启动校验\n```\n\n"
        "正文之后\n\n<pre>原生代码</pre>\n\n"
        "<script>隐藏脚本</script>\n\n"
        '<style>.hidden::after { content: "隐藏样式"; }</style>\n\n'
        "<noscript>隐藏降级</noscript>\n\n"
        "<template><template>隐藏内层模板</template>隐藏模板尾部</template>\n\n"
        "<template><noscript>隐藏混合内层</noscript>隐藏混合尾部</template>\n\n"
        "隐藏标签之后\n", encoding="utf-8"
    )
    output = tmp_path / "站点"
    result = subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", *command, str(source), "--out", str(output)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    script = (output / static_directory / "search-index.js").read_text(encoding="utf-8")
    pages = json.loads(script.partition("=")[2].strip().removesuffix(";"))["pages"]
    path = quote(Path(filename).with_suffix(".html").as_posix(), safe="/@:+-._~")
    page = next(page for page in pages if page["path"] == path)
    document = output / unquote(page["path"])
    assert document.is_file()
    text = " ".join(section["text"] for section in page["sections"])
    terms = ["开篇说明", "正文之前", "启动校验", "正文之后", "原生代码", "隐藏标签之后"]
    assert [text.index(term) for term in terms] == sorted(text.index(term) for term in terms)
    for hidden_text in (
        "隐藏脚本", "隐藏样式", "隐藏降级", "隐藏内层模板", "隐藏模板尾部",
        "隐藏混合内层", "隐藏混合尾部",
    ):
        assert hidden_text not in text
    ids = References(document).ids
    assert all(not section["id"] or section["id"] in ids for section in page["sections"])
