from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def run_module(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "doc_forge", *arguments],
        cwd=REPOSITORY_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def test_module_entrypoint_shows_help() -> None:
    result = run_module("--help")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "用法：doc-forge" in result.stdout
    assert "link-audit" in result.stdout
    assert "check-links" in result.stdout
    assert "image-alt-check" in result.stdout


def test_module_entrypoint_shows_check_links_help_in_chinese() -> None:
    result = run_module("check-links", "--help")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "用法：doc-forge check-links" in result.stdout
    assert "外部 URL 未检查" in result.stdout


def test_module_entrypoint_shows_image_alt_check_help_in_chinese() -> None:
    result = run_module("image-alt-check", "--help")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "用法：doc-forge image-alt-check" in result.stdout
    assert "递归检查文档目录" in result.stdout


def test_module_entrypoint_shows_html_bundle_help_in_chinese() -> None:
    result = run_module("html", "--help")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "用法：doc-forge html" in result.stdout
    assert "--bundle" in result.stdout
    assert "文档包/index.html" in result.stdout


def test_module_entrypoint_check_links_reports_failures_and_passes_after_repairs(
    tmp_path: Path,
) -> None:
    guides = tmp_path / "guides"
    guides.mkdir()
    guide = guides / "安装 指南.md"
    guide_markdown = "# 安装步骤\n\n## 示例\n\n## 示例\n"
    guide.write_text(guide_markdown, encoding="utf-8")
    index = guides / "index.md"
    missing_anchor_url = "安装%20指南.md#%E6%9C%AA%E6%94%B6%E5%BD%95"
    markdown = (
        "# 检查示例\n\n"
        "[文内标题](#检查示例)\n"
        "[重复标题](安装%20指南.md#示例-1)\n"
        f"[失效锚点]({missing_anchor_url})\n"
        "[失效文件](missing.md)\n"
        "[外部链接](https://example.invalid/unchecked)\n"
    )
    index.write_text(markdown, encoding="utf-8")

    failed = run_module("check-links", str(tmp_path))

    assert failed.returncode == 1, failed.stdout + failed.stderr
    assert "发现 2 个失效链接" in failed.stdout
    assert (
        "guides/index.md:5  失效锚点 → 安装 指南.md#未收录"
        f"（原始链接：{missing_anchor_url}）  标题锚点不存在"
        in failed.stdout
    )
    assert "guides/index.md:6  失效文件 → missing.md  目标文件不存在" in failed.stdout
    assert "外部 URL 未检查" in failed.stdout
    assert "example.invalid" not in failed.stdout
    assert index.read_text(encoding="utf-8") == markdown
    assert guide.read_text(encoding="utf-8") == guide_markdown

    repaired_markdown = markdown.replace(
        missing_anchor_url, "安装%20指南.md#示例"
    ).replace("missing.md", "安装%20指南.md")
    index.write_text(repaired_markdown, encoding="utf-8")
    repaired = run_module("check-links", str(index))

    assert repaired.returncode == 0, repaired.stdout + repaired.stderr
    assert "未发现失效链接" in repaired.stdout
    assert "外部 URL 未检查" in repaired.stdout
    assert "example.invalid" not in repaired.stdout
    assert index.read_text(encoding="utf-8") == repaired_markdown
    assert guide.read_text(encoding="utf-8") == guide_markdown


def test_module_entrypoint_check_links_rejects_web_option(tmp_path: Path) -> None:
    result = run_module("check-links", str(tmp_path), "--check-web")

    assert result.returncode == 2, result.stdout + result.stderr
    assert "无法识别的参数：--check-web" in result.stderr


def test_module_entrypoint_image_alt_check_scans_files_and_directories(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    nested = docs / "nested"
    nested.mkdir(parents=True)
    index = docs / "index.md"
    index.write_text(
        "# 首页\n\n![ ](images/one.png)\n![装饰图](images/two.png)\n",
        encoding="utf-8",
    )
    chapter = nested / "chapter.md"
    chapter.write_text("# 章节\n\n![](../images/three.png)\n", encoding="utf-8")

    failed = run_module("image-alt-check", str(docs))

    assert failed.returncode == 1, failed.stdout + failed.stderr
    assert "发现 2 个缺少替代文本的图片" in failed.stdout
    assert "index.md:3  images/one.png" in failed.stdout
    assert "nested/chapter.md:3  ../images/three.png" in failed.stdout

    index.write_text(
        index.read_text(encoding="utf-8").replace("![ ]", "![图片]"), encoding="utf-8"
    )
    chapter.write_text(
        chapter.read_text(encoding="utf-8").replace("![]", "![章节插图]"), encoding="utf-8"
    )

    passed = run_module("image-alt-check", str(index))

    assert passed.returncode == 0, passed.stdout + passed.stderr
    assert "未发现缺少替代文本的图片" in passed.stdout


def test_module_entrypoint_exports_markdown_link_audit_report(tmp_path: Path) -> None:
    source = tmp_path / "docs"
    source.mkdir()
    (source / "index.md").write_text(
        "# Links\n\n[Missing page](missing.md)\n",
        encoding="utf-8",
    )
    report = tmp_path / "reports" / "link-audit.md"

    result = run_module(
        "link-audit",
        str(source),
        "--format",
        "markdown",
        "--output",
        str(report),
    )

    assert result.returncode == 1, result.stdout + result.stderr
    markdown = report.read_text(encoding="utf-8")
    assert "# Markdown 链接检查报告" in markdown
    assert (
        "| `index.md` | 3 | Missing page | `missing.md` | 失效 | 目标文件不存在 |"
        in markdown
    )
