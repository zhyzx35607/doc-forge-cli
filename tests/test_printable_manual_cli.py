from __future__ import annotations

import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

import pytest

from doc_forge.navigation_order import ordered_navigation_paths
from doc_forge.render import build_site


class _Page(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__(convert_charrefs=True)
        self.titles: list[str] = []
        self.headings: list[str] = []
        self.navigation_labels: list[str | None] = []
        self.links: list[str | None] = []
        self._text: list[str] | None = None
        self._text_tag: str | None = None
        self._in_heading_anchor = False
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"title", "h1"}:
            self._text = self.titles if tag == "title" else self.headings
            self._text.append("")
            self._text_tag = tag
        if tag == "nav":
            self.navigation_labels.append(dict(attrs).get("aria-label"))
        if tag == "a":
            attributes = dict(attrs)
            self.links.append(attributes.get("href"))
            self._in_heading_anchor = "heading-anchor" in (attributes.get("class") or "").split()

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._in_heading_anchor = False
        if tag == self._text_tag:
            self._text = None
            self._text_tag = None

    def handle_data(self, data: str) -> None:
        if self._text is not None and not self._in_heading_anchor:
            self._text[-1] += data


def _run_html(*arguments: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "html", *map(str, arguments)],
        cwd=Path(__file__).resolve().parents[1],
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )


def _source_files(source: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in source.rglob("*") if path.is_file()}


def test_html_directory_uses_actual_grouped_website_navigation_order(tmp_path: Path) -> None:
    source = tmp_path / "文档"
    chapters = {
        "index.md": "起始页",
        "guides/z.markdown": "指南尾章",
        "guides/deep/z.mdown": "深层末章",
        "guides/deep/a.MD": "深层首章",
    }
    for relative, heading in chapters.items():
        chapter = source / relative
        chapter.parent.mkdir(parents=True, exist_ok=True)
        chapter.write_text(f"# {heading}\n\n{heading}正文。\n", encoding="utf-8")
    first = source / "guides" / "deep" / "a.MD"
    first.write_text(first.read_text(encoding="utf-8") + "\n![本地图示](map.svg)\n", encoding="utf-8")
    (first.parent / "map.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
        '<rect width="10" height="10"/></svg>',
        encoding="utf-8",
    )
    (source / "ignored.txt").write_text("# 不应导出的文件\n", encoding="utf-8")
    nav_order = ["./guides/deep/a.MD", "index", "guides\\z.markdown", "guides/deep/z.mdown"]
    (source / "doc-forge.toml").write_text(
        'title = "配置手册"\nnav_order = ['
        + ", ".join(f"'{relative}'" for relative in nav_order)
        + "]\n",
        encoding="utf-8",
    )
    originals = _source_files(source)
    output = tmp_path / "交付" / "手册.html"
    expected_order = [
        Path("guides/deep/a.MD"),
        Path("guides/deep/z.mdown"),
        Path("guides/z.markdown"),
        Path("index.md"),
    ]

    result = _run_html(source, "--out", output)

    assert result.returncode == 0, result.stderr
    markup = output.read_text(encoding="utf-8")
    manual = _Page(markup)
    assert manual.titles == ["配置手册"]
    assert manual.headings == ["配置手册", *(chapters[path.as_posix()] for path in expected_order)]
    assert manual.navigation_labels == ["文档目录"]
    assert "不应导出的文件" not in markup
    assert 'src="data:image/svg+xml;base64,' in markup
    assert "已生成离线可打印手册" in result.stdout
    assert "Ctrl+P" in result.stdout and "Command+P" in result.stdout
    assert "无需联网或启动服务" in result.stdout
    assert list(output.parent.iterdir()) == [output]
    assert ordered_navigation_paths(map(Path, chapters), nav_order) == expected_order

    site = tmp_path / "site"
    assert build_site(source, site, "配置手册", nav_order) == []
    website = (site / "index.html").read_text(encoding="utf-8")
    navigation = website.split('<nav aria-label="Handbook pages">', 1)[1].split("</nav>", 1)[0]
    assert [unquote(href or "") for href in _Page(navigation).links] == [
        path.with_suffix(".html").as_posix() for path in expected_order
    ]
    assert _source_files(source) == originals


@pytest.mark.parametrize(
    ("toc_arguments", "show_toc"),
    [((), True), (("--no-toc",), False)],
    ids=["默认目录", "关闭目录"],
)
def test_html_directory_defaults_title_and_keeps_single_chapter_manual_header(
    tmp_path: Path, toc_arguments: tuple[str, ...], show_toc: bool,
) -> None:
    source = tmp_path / "field_guide"
    source.mkdir()
    chapter = source / "notes.md"
    chapter.write_text("目录中唯一的篇章，原稿没有标题。\n", encoding="utf-8")
    output = tmp_path / "guide.html"

    result = _run_html(source, "-o", output, *toc_arguments)

    assert result.returncode == 0, result.stderr
    manual = _Page(output.read_text(encoding="utf-8"))
    assert manual.titles == ["Field Guide"]
    assert manual.headings == ["Field Guide", "notes"]
    assert bool(manual.navigation_labels) is show_toc
    assert chapter.read_text(encoding="utf-8") == "目录中唯一的篇章，原稿没有标题。\n"


def test_html_directory_explicit_title_overrides_configuration(tmp_path: Path) -> None:
    source = tmp_path / "handbook"
    source.mkdir()
    (source / "chapter.md").write_text("# 正文章节\n", encoding="utf-8")
    (source / "doc-forge.toml").write_text('title = "配置标题"\n', encoding="utf-8")
    output = tmp_path / "manual.html"
    title = "指定 <离线> & 可打印手册"

    result = _run_html(source, "--output", output, "--title", title)

    assert result.returncode == 0, result.stderr
    manual = _Page(output.read_text(encoding="utf-8"))
    assert manual.titles == [title]
    assert manual.headings == [title, "正文章节"]


def test_html_directory_requires_explicit_output(tmp_path: Path) -> None:
    source = tmp_path / "文档"
    source.mkdir()
    (source / "chapter.md").write_text("# 原始篇章\n", encoding="utf-8")
    originals = _source_files(source)

    result = _run_html(source)

    assert result.returncode == 2
    assert "--out" in result.stderr and "指定" in result.stderr
    assert _source_files(source) == originals
    assert set(tmp_path.iterdir()) == {source}


@pytest.mark.parametrize("other_is_directory", [False, True], ids=["目录和文件", "多个目录"])
@pytest.mark.parametrize("directory_first", [False, True], ids=["目录在后", "目录在前"])
def test_html_directory_rejects_mixed_inputs_without_replacing_output(
    tmp_path: Path, other_is_directory: bool, directory_first: bool,
) -> None:
    source = tmp_path / "文档"
    source.mkdir()
    (source / "chapter.md").write_text("# 第一篇章\n", encoding="utf-8")
    other = tmp_path / ("另一目录" if other_is_directory else "another.md")
    if other_is_directory:
        other.mkdir()
        (other / "chapter.md").write_text("# 第二篇章\n", encoding="utf-8")
    else:
        other.write_text("# 第二篇章\n", encoding="utf-8")
    output = tmp_path / "manual.html"
    output.write_text("已有交付文件", encoding="utf-8")
    originals = _source_files(tmp_path)
    inputs = [source, other] if directory_first else [other, source]

    result = _run_html(*inputs, "--out", output)

    assert result.returncode == 2
    assert "混合输入" in result.stderr
    assert _source_files(tmp_path) == originals


@pytest.mark.parametrize(
    ("failure", "diagnostic"),
    [
        ("empty", "没有可导出的 Markdown 文件"),
        ("blank", "不能为空"),
        ("missing-image", "图片"),
        ("invalid-config", "nav_order"),
        ("blank-title", "标题"),
    ],
    ids=["空目录", "空白篇章", "缺少图片", "错误配置", "空白标题"],
)
def test_html_directory_failures_preserve_sources_and_existing_output(
    tmp_path: Path, failure: str, diagnostic: str,
) -> None:
    source = tmp_path / "文档"
    source.mkdir()
    if failure == "empty":
        (source / "notes.txt").write_text("不是 Markdown 文件", encoding="utf-8")
    else:
        content = " \n" if failure == "blank" else "# 原始篇章\n"
        if failure == "missing-image":
            content += "\n![不存在的图示](missing.png)\n"
        (source / "chapter.md").write_text(content, encoding="utf-8")
    if failure == "invalid-config":
        (source / "doc-forge.toml").write_text("nav_order = [123]\n", encoding="utf-8")
    output = tmp_path / "manual.html"
    output.write_text("已有交付文件", encoding="utf-8")
    originals = _source_files(tmp_path)
    original_paths = set(tmp_path.rglob("*"))
    title_arguments = ("--title", " \t ") if failure == "blank-title" else ()

    result = _run_html(source, "--out", output, *title_arguments)

    assert result.returncode == 2
    assert diagnostic in result.stderr
    assert _source_files(tmp_path) == originals
    assert set(tmp_path.rglob("*")) == original_paths


def test_html_directory_rejects_output_hardlinked_to_later_input(tmp_path: Path) -> None:
    source = tmp_path / "文档"
    source.mkdir()
    (source / "a.md").write_text("# 第一篇章\n", encoding="utf-8")
    later = source / "z.md"
    later.write_text("# 后续篇章\n", encoding="utf-8")
    output = tmp_path / "manual.html"
    output.hardlink_to(later)
    originals = _source_files(tmp_path)

    result = _run_html(source, "--out", output)

    assert result.returncode == 2
    assert "覆盖输入文件" in result.stderr
    assert _source_files(tmp_path) == originals


def test_html_help_describes_directory_title_printing_and_output_requirements() -> None:
    result = _run_html("--help")

    assert result.returncode == 0, result.stderr
    assert "--title" in result.stdout and "--no-toc" in result.stdout
    assert "HTML 标题" in result.stdout and "目录模式同时显示为手册页首" in result.stdout
    assert "网站导航顺序" in result.stdout and "doc-forge.toml" in result.stdout
    assert "单个 Markdown 文件未指定输出路径" in result.stdout
    assert "目录不能与其他输入混用" in result.stdout
    assert "Ctrl+P / Command+P" in result.stdout
