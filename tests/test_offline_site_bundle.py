from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, unquote
from zipfile import ZipFile

import pytest

from doc_forge.offline_site import build_offline_site, bundle_offline_site


@pytest.fixture
def offline_site(tmp_path: Path) -> Path:
    source = tmp_path / "中文资料"
    (source / "章节").mkdir(parents=True)
    (source / "assets").mkdir()
    (source / "index.md").write_text(
        "# 离线手册\n\n"
        "请阅读[操作指南](章节/阅读指南.md#关键步骤)。\n\n"
        "![本地流程图](assets/流程.svg)\n",
        encoding="utf-8",
    )
    (source / "章节" / "阅读指南.md").write_text(
        "# 阅读指南\n\n## 关键步骤\n\n"
        "离线搜索专用短语可以通过本地索引找到。\n",
        encoding="utf-8",
    )
    (source / "assets" / "流程.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><title>本地流程图</title></svg>\n',
        encoding="utf-8",
    )

    output = tmp_path / "生成的中文阅读站"
    build_offline_site(source, output, "离线手册示例")
    return output


def _site_files(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def test_build_offline_site_copies_resources_referenced_by_raw_html(tmp_path: Path) -> None:
    source = tmp_path / "文档源"
    (source / "assets").mkdir(parents=True)
    (source / "index.md").write_text(
        '<img src="assets/流程.svg" alt="流程图">\n', encoding="utf-8"
    )
    image = source / "assets" / "流程.svg"
    image.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>\n', encoding="utf-8")
    output = tmp_path / "生成站点"

    build_offline_site(source, output)

    assert (output / "assets" / "流程.svg").read_bytes() == image.read_bytes()
    assert 'src="assets/流程.svg"' in (output / "index.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("as_zip", [False, True], ids=["目录", "ZIP"])
def test_build_and_bundle_preserve_srcset_asset_with_comma(
    tmp_path: Path, as_zip: bool
) -> None:
    source = tmp_path / "文档源"
    (source / "章节").mkdir(parents=True)
    (source / "assets").mkdir()
    (source / "章节" / "指南.md").write_text(
        '# 指南\n\n<img srcset="../assets/逗号,图.svg 1x" alt="响应式图片">\n',
        encoding="utf-8",
    )
    image = source / "assets" / "逗号,图.svg"
    image.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>\n', encoding="utf-8")
    site = tmp_path / "阅读站"
    build_offline_site(source, site)

    assert (site / "assets" / image.name).read_bytes() == image.read_bytes()

    output = tmp_path / ("阅读站.zip" if as_zip else "交付站")
    bundle_offline_site(site, output)
    if as_zip:
        with ZipFile(output) as archive:
            assert archive.testzip() is None
            assert archive.read("assets/逗号,图.svg") == image.read_bytes()
    else:
        assert (output / "assets" / image.name).read_bytes() == image.read_bytes()


def test_build_offline_site_rejects_output_symlink_without_removing_target(tmp_path: Path) -> None:
    source = tmp_path / "文档源"
    source.mkdir()
    (source / "index.md").write_text("# 离线手册\n", encoding="utf-8")
    target = tmp_path / "已有目录"
    target.mkdir()
    sentinel = target / "保留文件.txt"
    sentinel.write_text("不得删除", encoding="utf-8")
    output = tmp_path / "输出链接"
    output.symlink_to(target, target_is_directory=True)

    with pytest.raises(ValueError, match="输出目录不能是符号链接"):
        build_offline_site(source, output)

    assert sentinel.read_text(encoding="utf-8") == "不得删除"


def test_site_build_cli_rejects_output_symlink_without_modifying_files(tmp_path: Path) -> None:
    source = tmp_path / "文档源"
    source.mkdir()
    (source / "index.md").write_text("# 离线手册\n\n保留原始文档。\n", encoding="utf-8")
    original_source = _site_files(source)
    target = tmp_path / "已有目录"
    target.mkdir()
    sentinel = target / "保留文件.txt"
    sentinel.write_text("不得删除", encoding="utf-8")
    original_target = _site_files(target)
    output = tmp_path / "输出链接"
    output.symlink_to(target, target_is_directory=True)

    result = subprocess.run(
        [
            sys.executable, "-m", "doc_forge", "site", "build",
            str(source), "--out", str(output),
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )

    assert result.returncode != 0, result.stdout + result.stderr
    assert "输出目录不能是符号链接" in result.stderr
    assert "Traceback" not in result.stdout + result.stderr
    assert output.is_symlink()
    assert _site_files(target) == original_target
    assert _site_files(source) == original_source


def test_build_offline_site_rejects_asset_collision_before_replacing_output(tmp_path: Path) -> None:
    source = tmp_path / "文档源"
    source.mkdir()
    (source / "index.md").write_text("[资源](guide.html)\n", encoding="utf-8")
    (source / "guide.md").write_text("# 指南\n", encoding="utf-8")
    (source / "guide.html").write_text("资源内容\n", encoding="utf-8")
    output = tmp_path / "已有站点"
    output.mkdir()
    sentinel = output / "保留文件.txt"
    sentinel.write_text("不得清理", encoding="utf-8")

    with pytest.raises(ValueError, match="静态资源与生成页面或站点文件路径冲突"):
        build_offline_site(source, output)

    assert sentinel.read_text(encoding="utf-8") == "不得清理"


@pytest.mark.parametrize(
    "relative", ["print.md", "PRINT.MD", "PRINT.markdown", "print.html/章节.md", "PRINT.HTML/章节.md"]
)
def test_build_preserves_documents_that_share_the_default_print_page_name(
    tmp_path: Path, relative: str,
) -> None:
    source = tmp_path / "文档源"
    document = source / relative
    document.parent.mkdir(parents=True)
    document.write_text("# 保留原有文档\n", encoding="utf-8")
    original_source = _site_files(source)
    output = tmp_path / "生成站点"

    build_offline_site(source, output)

    print_page = output / "print-2.html"
    document_page = output / Path(relative).with_suffix(".html")
    assert "保留原有文档" in print_page.read_text(encoding="utf-8")
    for reading_page in (output / "index.html", document_page):
        markup = reading_page.read_text(encoding="utf-8")
        action = re.search(r'<a href="([^"]+)">打印整本手册</a>', markup)
        assert action, markup
        assert (reading_page.parent / unquote(action[1])).resolve() == print_page
    assert _site_files(source) == original_source


@pytest.mark.parametrize(
    "relative", ["print.html", "PRINT.HTML", "print.html/附件.txt", "PRINT.HTML/附件.txt"]
)
def test_build_preserves_assets_that_share_the_default_print_page_name(
    tmp_path: Path, relative: str,
) -> None:
    source = tmp_path / "文档源"
    resource = source / relative
    resource.parent.mkdir(parents=True)
    resource.write_text("原始附件\n", encoding="utf-8")
    (source / "index.md").write_text(f"# 手册\n\n[附件]({relative})\n", encoding="utf-8")
    original_source = _site_files(source)
    output = tmp_path / "生成站点"

    build_offline_site(source, output)

    assert (output / relative).read_bytes() == resource.read_bytes()
    assert 'href="./print-2.html">打印整本手册</a>' in (output / "index.html").read_text(encoding="utf-8")
    print_markup = unquote((output / "print-2.html").read_text(encoding="utf-8"))
    assert f'href="{relative}"' in print_markup
    assert print_markup.count('class="manual-chapter"') == 1
    assert _site_files(source) == original_source


def test_build_chooses_a_deterministic_print_page_name_after_multiple_collisions(tmp_path: Path) -> None:
    source = tmp_path / "文档源"
    source.mkdir()
    (source / "index.md").write_text("# 手册\n\n[附件](PRINT-3.HTML)\n", encoding="utf-8")
    (source / "print.md").write_text("# 原有打印指南\n", encoding="utf-8")
    (source / "print-2.md").write_text("# 原有打印步骤\n", encoding="utf-8")
    resource = source / "PRINT-3.HTML"
    resource.write_text("原始附件\n", encoding="utf-8")
    original_source = _site_files(source)
    output = tmp_path / "生成站点"

    build_offline_site(source, output)

    print_page = output / "print-4.html"
    assert print_page.read_text(encoding="utf-8").count('class="manual-chapter"') == 3
    for reading_name in ("index.html", "print.html", "print-2.html"):
        assert 'href="./print-4.html">打印整本手册</a>' in (output / reading_name).read_text(encoding="utf-8")
    assert (output / "PRINT-3.HTML").read_bytes() == resource.read_bytes()
    first_build = _site_files(output)
    build_offline_site(source, output)
    assert _site_files(output) == first_build
    assert _site_files(source) == original_source


@pytest.mark.parametrize("as_zip", [False, True], ids=["目录", "ZIP"])
def test_bundle_preserves_chinese_pages_search_and_static_resources(
    offline_site: Path, tmp_path: Path, as_zip: bool
) -> None:
    expected = _site_files(offline_site)
    output = tmp_path / ("中文交付包.zip" if as_zip else "中文交付站")

    assert bundle_offline_site(offline_site, output) == output

    if as_zip:
        with ZipFile(output) as archive:
            assert archive.testzip() is None
            actual = {name: archive.read(name) for name in archive.namelist()}
    else:
        actual = _site_files(output)

    assert actual == expected
    assert "print.html" in actual
    assert "章节/阅读指南.html" in actual
    assert "assets/流程.svg" in actual
    for resource in (
        "_offline_site/offline-site.css",
        "_offline_site/offline-site.js",
        "_offline_site/search-index.js",
    ):
        assert resource in actual

    print_markup = actual["print.html"].decode("utf-8")
    assert print_markup.count('class="manual-chapter"') == 2
    assert 'href="#document-2-%E5%85%B3%E9%94%AE%E6%AD%A5%E9%AA%A4"' in print_markup
    assert 'src="assets/%E6%B5%81%E7%A8%8B.svg"' in print_markup

    search_script = actual["_offline_site/search-index.js"].decode("utf-8")
    payload_match = re.search(
        r"window\.DOC_FORGE_SEARCH\s*=\s*(\{.*\});?\s*$", search_script, re.S
    )
    assert payload_match, search_script
    pages = json.loads(payload_match.group(1))["pages"]
    guide = next(page for page in pages if unquote(page["path"]) == "章节/阅读指南.html")
    assert any(
        "离线搜索专用短语" in section["text"] for section in guide["sections"]
    )


@pytest.mark.parametrize(
    ("damage", "error_message"),
    [
        ("missing-resource", "站点缺少被引用的页面或静态资源"),
        ("escaping-resource", "站点链接超出输出目录"),
        ("missing-static-file", "离线站点缺少必要资源"),
    ],
    ids=["缺少本地资源", "资源链接越界", "缺少站点静态资源"],
)
def test_invalid_or_missing_resources_are_rejected_before_target_creation(
    offline_site: Path, tmp_path: Path, damage: str, error_message: str
) -> None:
    index = offline_site / "index.html"
    if damage == "missing-resource":
        with index.open("a", encoding="utf-8") as page:
            page.write('<img src="assets/不存在.svg">\n')
    elif damage == "escaping-resource":
        with index.open("a", encoding="utf-8") as page:
            page.write('<img src="../站点外/不应访问.svg">\n')
    else:
        (offline_site / "_offline_site" / "offline-site.js").unlink()

    output_parent = tmp_path / "尚未创建的交付目录"
    output = output_parent / "阅读站"

    with pytest.raises(ValueError, match=error_message):
        bundle_offline_site(offline_site, output)

    assert not output.exists()
    assert not output_parent.exists()


@pytest.mark.parametrize(
    ("original", "damaged", "error_message"),
    [
        pytest.param('"pages":', '"pages"::', "搜索索引无法解析", id="损坏JSON"),
        pytest.param(
            quote("章节/阅读指南.html"),
            quote("章节/缺失页面.html"),
            "搜索索引指向缺失页面",
            id="索引页面缺失",
        ),
        pytest.param(
            '"id":"关键步骤"',
            '"id":"不存在的中文锚点"',
            "搜索索引",
            id="索引章节锚点缺失",
        ),
        pytest.param(
            "window.DOC_FORGE_SEARCH", "// window.DOC_FORGE_SEARCH", "搜索索引",
            id="索引赋值被注释",
        ),
        pytest.param(
            ";\n", ";\nconst = ;\n", "搜索索引", id="索引有无效脚本后缀"
        ),
    ],
)
def test_bundle_rejects_damaged_search_index(
    offline_site: Path, tmp_path: Path, original: str, damaged: str, error_message: str
) -> None:
    search_index = offline_site / "_offline_site" / "search-index.js"
    script = search_index.read_text(encoding="utf-8")
    assert original in script
    search_index.write_text(script.replace(original, damaged, 1), encoding="utf-8")
    output = tmp_path / "交付目录" / "阅读站.zip"

    with pytest.raises(ValueError, match=error_message):
        bundle_offline_site(offline_site, output)

    assert not output.exists()
    assert not output.parent.exists()


def test_missing_css_image_fails_through_api_and_cli(offline_site: Path, tmp_path: Path) -> None:
    stylesheet = offline_site / "_offline_site" / "offline-site.css"
    with stylesheet.open("a", encoding="utf-8") as css:
        css.write('\nbody { background-image: url("../assets/缺失背景.svg"); }\n')
    output = tmp_path / "交付目录" / "阅读站.zip"
    error_message = "站点缺少 CSS 引用的静态资源"

    with pytest.raises(ValueError, match=error_message):
        bundle_offline_site(offline_site, output)

    result = subprocess.run(
        [
            sys.executable, "-m", "doc_forge", "site", "bundle",
            str(offline_site), "--out", str(output),
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )

    assert result.returncode != 0, result.stdout + result.stderr
    assert error_message in result.stderr and "缺失背景.svg" in result.stderr
    assert "Traceback" not in result.stdout + result.stderr
    assert not output.exists()
    assert not output.parent.exists()


def test_bundle_cli_uses_bundle_usage_for_missing_source(tmp_path: Path) -> None:
    missing_site = tmp_path / "不存在的站点"
    output = tmp_path / "阅读站.zip"
    result = subprocess.run(
        [
            sys.executable, "-m", "doc_forge", "site", "bundle",
            str(missing_site), "--out", str(output),
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )

    assert result.returncode == 2, result.stdout + result.stderr
    assert "用法：doc-forge site bundle" in result.stderr
    assert "离线站点目录不存在" in result.stderr
    assert "Traceback" not in result.stdout + result.stderr


def test_bundle_rejects_absolute_file_url(offline_site: Path, tmp_path: Path) -> None:
    reference = (offline_site / "assets" / "流程.svg").as_uri()
    with (offline_site / "index.html").open("a", encoding="utf-8") as page:
        page.write(f'<img src="{reference}">\n')
    output = tmp_path / "交付目录" / "阅读站.zip"

    with pytest.raises(ValueError, match="file:"):
        bundle_offline_site(offline_site, output)

    assert not output.exists()
    assert not output.parent.exists()


@pytest.mark.parametrize(
    ("markup", "missing_file"),
    [
        pytest.param(
            '<img src="assets/流程.svg" srcset="assets/流程.svg 1x, assets/缺失的响应式图片.svg 2x">',
            "缺失的响应式图片.svg",
            id="响应式图片",
        ),
        pytest.param(
            '<div style="background-image: url(\'assets/缺失的背景.svg\')"></div>',
            "缺失的背景.svg",
            id="内联样式属性",
        ),
        pytest.param(
            '<style>body { background-image: url("assets/缺失的样式图片.svg"); }</style>',
            "缺失的样式图片.svg",
            id="内联样式表",
        ),
    ],
)
def test_bundle_rejects_missing_resources_in_html(
    offline_site: Path, tmp_path: Path, markup: str, missing_file: str
) -> None:
    with (offline_site / "index.html").open("a", encoding="utf-8") as page:
        page.write(f"{markup}\n")
    output = tmp_path / "交付目录" / "阅读站.zip"

    with pytest.raises(ValueError, match=re.escape(missing_file)):
        bundle_offline_site(offline_site, output)

    assert not output.exists()
    assert not output.parent.exists()


def test_bundle_preserves_existing_output(offline_site: Path, tmp_path: Path) -> None:
    output = tmp_path / "已有阅读站.zip"
    with ZipFile(output, "w") as archive:
        archive.writestr("原有文件.txt", "原有交付")
    original = output.read_bytes()

    with pytest.raises(ValueError, match="打包输出已存在"):
        bundle_offline_site(offline_site, output)

    assert output.read_bytes() == original


def test_bundle_rejects_output_inside_source_site(offline_site: Path) -> None:
    output = offline_site / "交付目录" / "阅读站.zip"

    with pytest.raises(ValueError, match="打包输出必须放在离线站点目录之外"):
        bundle_offline_site(offline_site, output)

    assert not output.exists()
    assert not output.parent.exists()
