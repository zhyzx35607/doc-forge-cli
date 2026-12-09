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
        "<!-- notes: 讲者提示：打印时应隐藏这条备注。 -->\n",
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
    assert copied_images[0].read_bytes() == image.read_bytes()
    assert (output / "_docforge" / "slides.css").is_file()
    assert (output / "_docforge" / "slides.js").is_file()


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
        "# 第一页\n\n***\n\n___\n\n"
        "```text\n---\n```\n\n"
        "<!-- notes:\n讲者提示：保留备注中的分隔线。\n\n---\n继续备注。\n-->\n\n"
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
    assert "```text" not in page
