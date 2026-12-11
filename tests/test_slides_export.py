from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def test_cli_exports_offline_slides_with_page_content_and_local_image(tmp_path: Path) -> None:
    source = tmp_path / "talk.md"
    image = tmp_path / "assets" / "diagram.svg"
    image.parent.mkdir()
    image.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
    source.write_text(
        "---\ntitle: 仅供讲稿元数据\n---\n\n"
        "# 离线分享\n\n---\n\n## 代码与表格\n\n"
        "```text\n---\n```\n\n| 项目 | 状态 |\n| --- | --- |\n| 离线 | 就绪 |\n\n"
        "![图](assets/diagram.svg)\n\n"
        '<img alt="src=说明文字" src=assets/diagram.svg>\n\n'
        "<!-- notes: 讲者提示：打印时应隐藏这条备注。 -->\n",
        encoding="utf-8",
    )
    output = tmp_path / "presentation"
    result = subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "slides", str(source), "-o", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    page = (output / "index.html").read_text(encoding="utf-8")
    assert "<title>离线分享</title>" in page
    assert "Content-Security-Policy" in page
    assert "connect-src 'none'" in page
    assert page.count('class="slide"') == 2
    assert "仅供讲稿元数据" not in page
    assert 'href="#slide-2"' in page
    assert '<pre class="codehilite"><code>' in page
    assert "<table>" in page and "就绪" in page
    assert (
        '<aside class="speaker-notes" aria-label="讲者备注" hidden>'
        "<p>讲者提示：打印时应隐藏这条备注。</p>"
    ) in page
    slide_content = page.split('<div class="slide-content">', maxsplit=1)[1].split(
        "</div>", maxsplit=1
    )[0]
    assert "讲者提示：打印时应隐藏这条备注。" not in slide_content
    copied_images = list((output / "assets").glob("*.svg"))
    assert len(copied_images) == 1
    assert f'src="assets/{copied_images[0].name}"' in page
    assert page.count(f'src="assets/{copied_images[0].name}"') == 2
    assert "src=说明文字" in page
    assert copied_images[0].read_bytes() == image.read_bytes()
    assert (output / "_docforge" / "slides.css").is_file()
    assert (output / "_docforge" / "slides.js").is_file()


def test_cli_packages_shared_local_images(tmp_path: Path) -> None:
    talk_dir = tmp_path / "讲稿 与 素材"
    asset_dir = tmp_path / "共享图片"
    talk_dir.mkdir()
    asset_dir.mkdir()
    source = talk_dir / "离线分享.md"
    image = asset_dir / "架构 图.svg"
    image.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" aria-label="本地架构图"/>',
        encoding="utf-8",
    )
    source.write_text(
        "# 本地资源\n\n![架构图](<../共享图片/架构 图.svg>)\n\n"
        f"![绝对路径图](<{image.as_posix()}>)\n",
        encoding="utf-8",
    )
    output = tmp_path / "离线输出"

    result = subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "slides", str(source), "--out", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    page = (output / "index.html").read_text(encoding="utf-8")
    copied_images = list((output / "assets").glob("*.svg"))
    assert len(copied_images) == 1
    assert page.count(f'src="assets/{copied_images[0].name}"') == 2
    assert copied_images[0].read_bytes() == image.read_bytes()


def test_leading_page_marker_preserves_first_slide(tmp_path: Path) -> None:
    source = tmp_path / "talk.md"
    source.write_text("---\n# 第一页\n\n---\n\n# 第二页\n", encoding="utf-8")
    output = tmp_path / "presentation"
    result = subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "slides", str(source), "--out", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    page = (output / "index.html").read_text(encoding="utf-8")
    assert page.count('class="slide"') == 2
    assert "<h1>第一页</h1>" in page
    assert "<h1>第二页</h1>" in page


def test_only_standalone_page_markers_outside_notes_and_fences_split_slides(
    tmp_path: Path,
) -> None:
    source = tmp_path / "talk.md"
    source.write_text(
        "# 第一页 <!-- notes: 标题行里的提示 -->\n\n***\n\n___\n\n"
        "```text\n---\n```\n\n"
        "<!-- notes:\n讲者提示：保留备注中的分隔线。\n\n---\n继续备注。\n"
        "```text\n备注里的代码围栏故意不闭合。\n-->\n\n"
        "HTML 注释写作 `<!--`，此处仍是正文。\n\n"
        "---\n\n# 第二页\n",
        encoding="utf-8",
    )
    output = tmp_path / "presentation"
    result = subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "slides", str(source), "--out", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    page = (output / "index.html").read_text(encoding="utf-8")
    assert page.count('class="slide"') == 2
    assert "<hr>" in page
    assert "讲者提示：保留备注中的分隔线。" in page
    assert "HTML 注释写作 <code>&lt;!--</code>，此处仍是正文。" in page
    assert 'data-title="第一页"' in page
    slide_content = page.split('class="slide-content">', maxsplit=1)[1].split("</div>", maxsplit=1)[0]
    speaker_notes = page.split('class="speaker-notes"', maxsplit=1)[1].split("</aside>", maxsplit=1)[0]
    for note in ("标题行里的提示", "备注里的代码围栏故意不闭合。"):
        assert note not in slide_content
        assert note in speaker_notes
    assert "```text" not in page
