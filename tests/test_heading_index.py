from __future__ import annotations

from pathlib import Path

import pytest

from doc_forge import cli
from doc_forge.heading_index import render_toc


def test_render_toc_uses_heading_levels_and_unique_github_style_anchors() -> None:
    markdown = """# 项目概览

## 安装：准备环境

### 下载 [Doc Forge](https://example.com) 与 `uv`

### 下载 [Doc Forge](https://example.com) 与 `uv`

#### 高级选项

```
# 代码块里的假标题
```

部署说明
--------
"""

    toc = render_toc(markdown, max_depth=3)

    assert toc == """## 目录

- [项目概览](#项目概览)
  - [安装：准备环境](#安装准备环境)
    - [下载 Doc Forge 与 uv](#下载-doc-forge-与-uv)
    - [下载 Doc Forge 与 uv](#下载-doc-forge-与-uv-1)
  - [部署说明](#部署说明)"""


def test_render_toc_limits_depth_and_ignores_existing_managed_block() -> None:
    markdown = """# 文档

<!-- doc-forge:toc:start -->

## 旧目录

<!-- doc-forge:toc:end -->

#### 深层标题

## 正文
"""

    assert render_toc(markdown, max_depth=2) == "## 目录\n\n- [文档](#文档)\n  - [正文](#正文)"
    with pytest.raises(ValueError, match="没有可显示"):
        render_toc("#### 只有深层标题", max_depth=3)


@pytest.mark.parametrize("markdown", ["", "只有正文", "# !!!"])
def test_render_toc_rejects_documents_without_usable_anchors(markdown: str) -> None:
    with pytest.raises(ValueError, match="没有可显示"):
        render_toc(markdown)


def test_toc_cli_previews_and_writes_a_separate_file_without_changing_source(
    tmp_path: Path, capsys
) -> None:
    source = tmp_path / "长文.md"
    original = "# 使用指南\n\n## 安装\n\n正文。\n"
    source.write_text(original, encoding="utf-8")

    assert cli.main(["toc", str(source)]) == 0
    preview = capsys.readouterr().out
    assert "[安装](#安装)" in preview
    assert source.read_text(encoding="utf-8") == original

    output = tmp_path / "输出" / "目录.md"
    assert cli.main(["目录", str(source), "--out", str(output)]) == 0
    assert "已写入 Markdown 目录" in capsys.readouterr().out
    assert "[使用指南](../%E9%95%BF%E6%96%87.md#使用指南)" in output.read_text(encoding="utf-8")
    assert source.read_text(encoding="utf-8") == original


def test_toc_cli_inserts_and_replaces_the_managed_block(tmp_path: Path, capsys) -> None:
    source = tmp_path / "长文.md"
    original = (
        "---\ntitle: 指南\n---\n\n# 使用指南\n\n"
        "<!-- doc-forge:toc:start -->\n\n旧目录\n\n"
        "<!-- doc-forge:toc:end -->\n\n## 安装\n\n正文。\n"
    )
    source.write_text(original, encoding="utf-8")

    assert cli.main(["toc", str(source), "--in-place"]) == 0
    first = source.read_text(encoding="utf-8")
    assert first.startswith("---\ntitle: 指南\n---\n\n# 使用指南\n")
    assert first.count("<!-- doc-forge:toc:start -->") == 1
    assert "[安装](#安装)" in first
    assert first.endswith("## 安装\n\n正文。\n")

    assert cli.main(["toc", str(source), "--in-place", "--max-depth", "1"]) == 0
    second = source.read_text(encoding="utf-8")
    assert second.count("<!-- doc-forge:toc:start -->") == 1
    assert "[安装](#安装)" not in second
    assert second.endswith("## 安装\n\n正文。\n")
    capsys.readouterr()


def test_toc_cli_in_place_requires_markers_and_preserves_source_on_error(
    tmp_path: Path, capsys
) -> None:
    source = tmp_path / "没有标记.md"
    original = "# 使用指南\n\n## 安装\n\n正文。\n"
    source.write_bytes(original.encode("utf-8"))

    with pytest.raises(SystemExit) as result:
        cli.main(["toc", str(source), "--in-place"])

    assert result.value.code == 2
    assert "未找到成对的 Doc Forge 目录标记" in capsys.readouterr().err
    assert source.read_bytes() == original.encode("utf-8")


def test_toc_cli_in_place_preserves_crlf_line_endings(tmp_path: Path) -> None:
    source = tmp_path / "CRLF.md"
    original = (
        "# 使用指南\r\n\r\n"
        "<!-- doc-forge:toc:start -->\r\n\r\n旧目录\r\n\r\n"
        "<!-- doc-forge:toc:end -->\r\n\r\n"
        "## 安装\r\n\r\n正文。\r\n"
    )
    source.write_bytes(original.encode("utf-8"))

    assert cli.main(["toc", str(source), "--in-place"]) == 0

    updated = source.read_bytes()
    assert b"\r\n" in updated
    assert b"\n" not in updated.replace(b"\r\n", b"")
    assert "[安装](#安装)" in updated.decode("utf-8")


def test_toc_cli_help_describes_preview_and_write_modes(capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(["toc", "--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "默认只预览" in help_text
    assert "--in-place" in help_text
    assert "必须先存在成对的" in help_text
    assert "doc-forge:toc:start" in help_text
    assert "doc-forge:toc:end" in help_text
    assert "--max-depth 级数" in help_text
