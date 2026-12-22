from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote

import pytest

from doc_forge import cli
from doc_forge import html_export


def make_handbook(root: Path) -> Path:
    source = root / "source"
    (source / "guides").mkdir(parents=True)
    (source / "images").mkdir()
    (source / "doc-forge.toml").write_text(
        'title = "Field Manual"\nnav_order = ["guides/setup.md", "index.md"]\n',
        encoding="utf-8",
    )
    (source / "index.md").write_text(
        "# Welcome\n\nSee [setup](guides/setup.md#install). "
        "Missing: [old page](missing.md).\n",
        encoding="utf-8",
    )
    (source / "guides" / "setup.md").write_text(
        "# Setup\n\n## Install\n\nUse the amber compass to align the map.\n\n"
        "```python\nprint('ready')\n```\n\n![Map](../images/map.svg)\n",
        encoding="utf-8",
    )
    (source / "images" / "map.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
        '<circle cx="8" cy="8" r="6"/></svg>',
        encoding="utf-8",
    )
    return source


def run_build(
    source: Path, output: Path, *, reader_notes: bool = False
) -> subprocess.CompletedProcess[str]:
    command = ["doc-forge", "build", str(source), "--out", str(output)]
    if reader_notes:
        command.append("--reader-notes")
    return subprocess.run(
        command,
        text=True,
        capture_output=True,
        check=False,
    )


def test_html_bundle_cli_exports_one_markdown_file_to_directory(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    source = tmp_path / "说明.md"
    source.write_text("# 离线说明\n", encoding="utf-8")
    output = tmp_path / "说明包"
    calls: list[tuple[Path, Path, bool, str | None]] = []

    def export_bundle(
        markdown: Path, output_dir: Path, *, toc: bool, title: str | None
    ) -> Path:
        calls.append((markdown, output_dir, toc, title))
        return output_dir / "index.html"

    monkeypatch.setattr(html_export, "export_html_bundle", export_bundle)

    result = cli.main([
        "html", str(source), "--bundle", "--out", str(output), "--no-toc", "--title", "离线标题"
    ])

    assert result == 0
    assert calls == [(source.resolve(), output.resolve(), False, "离线标题")]
    output_text = capsys.readouterr().out
    assert f"已生成离线 HTML 文档包：{output.resolve() / 'index.html'}" in output_text
    assert "浏览器打开 index.html" in output_text
    assert "复制整个输出目录" in output_text


def test_html_bundle_cli_exports_explicit_markdown_files_in_order(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    first = tmp_path / "准备.md"
    second = tmp_path / "恢复.md"
    first.write_text("# 准备\n", encoding="utf-8")
    second.write_text("# 恢复\n", encoding="utf-8")
    output = tmp_path / "交接手册"
    calls: list[tuple[list[Path], Path, bool, str | None]] = []

    def export_bundle(
        markdown: list[Path], output_dir: Path, *, toc: bool, title: str | None
    ) -> Path:
        calls.append((markdown, output_dir, toc, title))
        return output_dir / "index.html"

    monkeypatch.setattr(html_export, "export_html_bundle", export_bundle)

    result = cli.main([
        "html", str(first), str(second), "--bundle", "--out", str(output),
        "--title", "交接手册",
    ])

    assert result == 0
    assert calls == [([first.resolve(), second.resolve()], output.resolve(), True, "交接手册")]
    output_text = capsys.readouterr().out
    assert f"已生成离线 HTML 文档包：{output.resolve() / 'index.html'}" in output_text
    assert "跨篇链接仅指向本次列出的文档" in output_text


def test_html_bundle_cli_requires_markdown_files_and_output_directory(
    tmp_path: Path, capsys
) -> None:
    source = tmp_path / "说明.md"
    source.write_text("# 说明\n", encoding="utf-8")
    directory = tmp_path / "文档目录"
    directory.mkdir()
    (directory / "index.md").write_text("# 首页\n", encoding="utf-8")

    invalid_arguments = [
        (["html", str(source), "--bundle"], "必须使用 --out 指定输出目录"),
        (
            ["html", str(directory), "--bundle", "--out", str(tmp_path / "包")],
            "不能输入目录",
        ),
    ]
    for arguments, expected_error in invalid_arguments:
        with pytest.raises(SystemExit) as result:
            cli.main(arguments)
        assert result.value.code == 2
        assert expected_error in capsys.readouterr().err


def test_html_help_documents_bundle_mode_in_chinese(capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(["html", "--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：doc-forge html" in help_text
    assert "--bundle" in help_text
    assert "明确列出的一个或多个 Markdown 文件" in help_text
    assert "文档包/index.html" in help_text
    assert "doc-forge html 文档.md --bundle --out 文档包" in help_text
    assert "doc-forge html 第一篇.md 第二篇.md --bundle --out 离线手册" in help_text


def test_html_portable_cli_embeds_images_and_reports_unembedded_resources(
    tmp_path: Path, capsys,
) -> None:
    source = tmp_path / "便携说明.md"
    image = tmp_path / "图片 空间.svg"
    image.write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"/>')
    markdown = (
        "# 便携说明\n\n![本地](<图片 空间.svg>)\n\n"
        "![远程](https://example.org/image.png)\n\n[附件](report.pdf)\n"
    )
    source.write_text(markdown, encoding="utf-8")
    output = tmp_path / "交付" / "便携说明.html"

    result = cli.main(["html", str(source), "--portable", "--out", str(output)])

    assert result == 0
    markup = output.read_text(encoding="utf-8")
    assert 'src="data:image/svg+xml;base64,' in markup
    assert '<nav aria-label="文档目录">' in markup
    assert '<h1 id="便携说明">' in markup
    output_text = capsys.readouterr().out
    assert "警告：" in output_text
    assert "远程图片未嵌入" in output_text
    assert "report.pdf" in output_text
    assert "仅本地图片已内嵌" in output_text
    assert "未嵌入资源需另行准备" in output_text
    assert source.read_text(encoding="utf-8") == markdown
    assert list(output.parent.iterdir()) == [output]


def test_html_portable_cli_preserves_title_and_toc_options(tmp_path: Path, capsys) -> None:
    source = tmp_path / "说明.md"
    source.write_text("# 原标题\n", encoding="utf-8")

    result = cli.main([
        "html", str(source), "--portable", "--no-toc", "--title", "便携标题",
    ])

    assert result == 0
    markup = source.with_suffix(".html").read_text(encoding="utf-8")
    assert "<title>便携标题</title>" in markup
    assert '<nav aria-label="文档目录">' not in markup
    assert "警告：" not in capsys.readouterr().out


def test_html_portable_directory_cli_does_not_promise_offline_resources(tmp_path: Path, capsys) -> None:
    directory = tmp_path / "文档"
    directory.mkdir()
    source = directory / "说明.md"
    source.write_text("# 手册\n\n![远程图片](https://example.org/image.png)\n", encoding="utf-8")
    output = tmp_path / "便携手册.html"

    result = cli.main(["html", str(directory), "--portable", "--out", str(output)])

    assert result == 0
    assert output.is_file()
    output_text = capsys.readouterr().out
    assert "已生成便携可打印手册" in output_text
    assert "远程图片未嵌入" in output_text
    assert "不能保证离线可用" in output_text
    assert "无需联网" not in output_text
    assert "Ctrl+P / Command+P" in output_text


def test_html_portable_cli_rejects_bundle_combination_without_output(
    tmp_path: Path, capsys,
) -> None:
    source = tmp_path / "说明.md"
    source.write_text("# 说明\n", encoding="utf-8")
    output = tmp_path / "输出.html"

    with pytest.raises(SystemExit) as result:
        cli.main(["html", str(source), "--portable", "--bundle", "--out", str(output)])

    assert result.value.code == 2
    diagnostic = capsys.readouterr().err
    assert "--portable" in diagnostic and "--bundle" in diagnostic
    assert not output.exists()


def test_html_help_documents_portable_mode_in_chinese(capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(["html", "--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "--portable" in help_text
    assert "doc-forge html 文档.md --portable --out 文档.html" in help_text
    assert "本地图片" in help_text
    assert "未嵌入资源需另行准备" in help_text


def test_nav_index_cli_generates_markdown_navigation_in_subprocess(tmp_path: Path) -> None:
    source = tmp_path / "文档"
    guide = source / "guides" / "first steps.md"
    home = source / "README.md"
    guide.parent.mkdir(parents=True)
    home.write_text("# 项目首页\n", encoding="utf-8")
    guide.write_text("---\ntitle: ignored\n---\n\n# 快速开始\n", encoding="utf-8")
    originals = {path: path.read_bytes() for path in (home, guide)}
    output = source / "navigation.md"

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "nav-index",
            str(source),
            "--out",
            str(output),
            "--title",
            "项目文档",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert f"已生成 Markdown 导航页：{output}" in result.stdout
    navigation = output.read_text(encoding="utf-8")
    assert "# 项目文档" in navigation
    assert "- [项目首页](README.md)" in navigation
    assert "- **guides**\n  - [快速开始](guides/first%20steps.md)" in navigation
    assert {path: path.read_bytes() for path in originals} == originals


def test_site_export_cli_rejects_output_symlink_without_touching_target(
    tmp_path: Path, capsys
) -> None:
    source = tmp_path / "文档"
    source.mkdir()
    (source / "README.md").write_text("# 原始文档\n", encoding="utf-8")
    target = tmp_path / "已有站点"
    target.mkdir()
    preserved = target / "保留.txt"
    preserved.write_text("原站点", encoding="utf-8")
    output_link = tmp_path / "站点链接"
    output_link.symlink_to(target, target_is_directory=True)

    with pytest.raises(SystemExit) as result:
        cli.main(["site-export", str(source), "--out", str(output_link)])

    assert result.value.code == 2
    diagnostic = capsys.readouterr().err
    assert "文档站导出失败" in diagnostic
    assert "不能是符号链接" in diagnostic
    assert preserved.read_text(encoding="utf-8") == "原站点"


def test_build_writes_navigable_handbook_and_reports_broken_link(tmp_path: Path) -> None:
    source = make_handbook(tmp_path)
    output = tmp_path / "site"

    result = run_build(source, output)

    assert result.returncode == 0, result.stderr
    assert "missing.md" in result.stdout + result.stderr
    assert (output / "index.html").is_file()
    assert (output / "guides" / "setup.html").is_file()
    assert (output / "images" / "map.svg").is_file()
    assert (output / "handbook.zip").is_file()

    home = (output / "index.html").read_text(encoding="utf-8")
    setup = (output / "guides" / "setup.html").read_text(encoding="utf-8")
    assert "Field Manual" in home
    assert home.index('href="guides/setup.html"') < home.index('href="index.html"')
    assert 'href="guides/setup.html#install"' in home
    assert 'id="install"' in setup
    assert 'href="#install"' in setup
    assert 'src="../images/map.svg"' in setup
    assert 'class="codehilite"' in setup
    assert "<span class=" in setup


def test_search_index_contains_page_text(tmp_path: Path) -> None:
    source = make_handbook(tmp_path)
    output = tmp_path / "site"

    result = run_build(source, output)

    assert result.returncode == 0, result.stderr
    search_page = output / "_docforge" / "search.html"
    assert search_page.is_file(), "build should include local search"
    search_html = search_page.read_text(encoding="utf-8").lower()
    assert 'id="handbook-index"' in search_html
    assert "amber compass" in search_html


def test_reader_notes_are_opt_in(tmp_path: Path) -> None:
    source = make_handbook(tmp_path)
    output = tmp_path / "site"

    plain_result = run_build(source, output)

    assert plain_result.returncode == 0, plain_result.stderr
    assert not (output / "_docforge" / "reader-notes.js").exists()
    assert "reader-notes" not in (output / "guides" / "setup.html").read_text(encoding="utf-8")

    notes_result = run_build(source, output, reader_notes=True)

    assert notes_result.returncode == 0, notes_result.stderr
    assert (output / "_docforge" / "reader-notes.js").is_file()
    assert (output / "_docforge" / "reader-notes.css").is_file()
    setup = (output / "guides" / "setup.html").read_text(encoding="utf-8")
    assert "reader-notes.js" in setup
    assert 'id="reader-notes-panel"' in setup
    handbook_id = re.search(r'data-handbook-id="([^"]+)"', setup).group(1)

    (source / "appendix.md").write_text("# Appendix\n", encoding="utf-8")
    rebuild_result = run_build(source, output, reader_notes=True)

    assert rebuild_result.returncode == 0, rebuild_result.stderr
    rebuilt_setup = (output / "guides" / "setup.html").read_text(encoding="utf-8")
    assert re.search(r'data-handbook-id="([^"]+)"', rebuilt_setup).group(1) == handbook_id


def test_release_notes_cli_passes_range_and_output(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "handbook"
    source.mkdir()
    output = source / "updates" / "v1.1.md"
    calls: list[tuple[Path, str, str, Path, list[str]]] = []

    def create_release_notes(
        handbook: Path,
        from_ref: str,
        to_ref: str,
        destination: Path,
        *,
        highlights: list[str] | None = None,
    ) -> Path:
        calls.append((handbook, from_ref, to_ref, destination, highlights or []))
        return destination

    monkeypatch.setattr(cli, "create_release_notes", create_release_notes)

    result = cli.main([
        "release-notes",
        "--from", "v1.0",
        "--to", "v1.1",
        "--source", str(source),
        "--output", str(output),
        "--highlight", "搜索更快",
        "--highlight", "构建更轻量",
    ])

    assert result == 0
    assert calls == [(source.resolve(), "v1.0", "v1.1", output.resolve(), ["搜索更快", "构建更轻量"])]


def test_merge_cli_previews_and_generates_offline_documents(tmp_path: Path, capsys) -> None:
    template = tmp_path / "邀请.md"
    source = tmp_path / "名单.csv"
    output = tmp_path / "生成结果"
    template.write_text("# {{姓名}}\n\n日期：{{日期}}\n\n{{内容}}\n", encoding="utf-8")
    source.write_text(
        '姓名,日期,内容\n林岚,2026-12-24,"请从东门签到。\n补充：带《邀请函》，字段 {{不存在}} 保持原样。"\n',
        encoding="utf-8",
    )

    assert cli.main(["merge", str(template), str(source), "--preview", "2"]) == 0
    preview = capsys.readouterr().out
    assert "林岚" in preview and r"2026\-12\-24" in preview
    assert "请从东门签到。" in preview and "补充：带《邀请函》" in preview
    assert r"\{\{不存在\}\}" in preview

    assert cli.main([
        "merge", str(template), str(source), "--out", str(output), "--name-field", "姓名"
    ]) == 0
    result = capsys.readouterr().out
    assert "已生成 1 份" in result
    assert (output / "index.html").is_file()
    markdown = (output / "doc-林岚.md").read_text(encoding="utf-8")
    page = (output / "doc-林岚.html").read_text(encoding="utf-8")
    index = (output / "index.html").read_text(encoding="utf-8")
    assert r"2026\-12\-24" in markdown and "补充：带《邀请函》" in markdown
    assert "林岚" in page and "补充：带《邀请函》" in page
    assert 'href="doc-%E6%9E%97%E5%B2%9A.html"' in index

    duplicate_source = tmp_path / "重名.csv"
    duplicate_source.write_text("姓名,日期,内容\n林岚,2026-12-24,甲\n林岚,2026-12-25,乙\n", encoding="utf-8")
    duplicate_output = tmp_path / "重复结果"
    assert cli.main([
        "merge", str(template), str(duplicate_source), "--out", str(duplicate_output),
        "--name-field", "姓名",
    ]) == 2
    warning = capsys.readouterr().out
    assert "文件名重复" in warning and "第 2、3 行" in warning
    assert not duplicate_output.exists()


def test_merge_help_is_in_chinese(capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(["merge", "--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：doc-forge merge" in help_text
    assert "CSV 字段按普通文本处理" in help_text
    assert "--preview CSV行号" in help_text


def test_nav_index_help_is_in_chinese(capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(["nav-index", "--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：doc-forge nav-index [-h] -o 输出文件 [--title 标题] 文档目录" in help_text
    assert "递归扫描 Markdown 文档，生成带目录层级和相对链接的 Markdown 导航页" in help_text
    assert "重复运行可更新由 Doc Forge 生成的导航页" in help_text
    assert "--title 标题" in help_text


def test_orphan_pages_cli_lists_paths_and_exports_report(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    source = tmp_path / "文档"
    source.mkdir()
    output = tmp_path / "报告" / "孤立页面.md"
    orphan_pages = ["guides/legacy.md", "附录/未链接.md"]
    scan_calls: list[Path] = []
    render_calls: list[list[str]] = []

    def scan(root: Path) -> list[str]:
        scan_calls.append(root)
        return orphan_pages

    def render(paths: list[str]) -> str:
        render_calls.append(paths)
        return "# 孤立页面报告\n\n- `guides/legacy.md`\n- `附录/未链接.md`\n"

    monkeypatch.setattr(cli, "scan_orphan_pages", scan)
    monkeypatch.setattr(cli, "render_markdown_report", render)

    result = cli.main(["orphan-pages", str(source), "--out", str(output)])

    terminal = capsys.readouterr().out
    assert result == 0
    assert scan_calls == [source.resolve()]
    assert render_calls == [orphan_pages]
    assert "发现 2 个孤立页面" in terminal
    assert terminal.index("guides/legacy.md") < terminal.index("附录/未链接.md")
    assert f"已保存孤立页面报告：{output.resolve()}" in terminal
    assert output.read_text(encoding="utf-8").startswith("# 孤立页面报告")


def test_orphan_pages_cli_reports_empty_result_as_success(tmp_path: Path, monkeypatch, capsys) -> None:
    source = tmp_path / "文档"
    source.mkdir()
    monkeypatch.setattr(cli, "scan_orphan_pages", lambda root: [])

    result = cli.main(["orphan-pages", str(source)])

    assert result == 0
    assert "未发现孤立页面" in capsys.readouterr().out


def test_orphan_pages_cli_uses_parser_error_for_missing_directory(tmp_path: Path, capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(["orphan-pages", str(tmp_path / "不存在")])

    assert result.value.code == 2
    assert "Markdown 文档目录不存在" in capsys.readouterr().err


def test_orphan_pages_help_is_in_chinese(capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(["orphan-pages", "--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：doc-forge orphan-pages" in help_text
    assert "文档目录" in help_text and "孤立页面" in help_text
    assert "--out 报告.md" in help_text


@pytest.mark.parametrize("answer", ["y", " YES ", "是"])
def test_assemble_cli_previews_in_order_and_confirms_before_building(
    tmp_path: Path, monkeypatch, capsys, answer: str
) -> None:
    first = tmp_path / "序言.md"
    second = tmp_path / "第一章.md"
    output = tmp_path / "完整手册.md"
    calls: list[tuple[list[Path], Path]] = []
    prompts: list[str] = []
    previews: list[str] = []

    def build_handbook(sources: list[Path], destination: Path) -> None:
        calls.append((sources, destination))

    def confirm(prompt: str) -> str:
        assert calls == []
        previews.append(capsys.readouterr().out)
        prompts.append(prompt)
        return answer

    monkeypatch.setattr(cli, "build_handbook", build_handbook)
    monkeypatch.setattr("builtins.input", confirm)

    result = cli.main(["assemble", str(first), str(second), "--out", str(output)])

    preview = previews[0]
    assert result == 0
    assert preview.index(f"1. {first}") < preview.index(f"2. {second}")
    assert f"输出路径：{output}" in preview
    assert prompts == ["确认生成？[y/N] "]
    assert calls == [([first, second], output)]


def test_assemble_cli_yes_skips_confirmation_and_passes_sources_unchanged(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    monkeypatch.chdir(tmp_path)
    sources = [Path("第二章.md"), Path("章节") / ".." / "序言.md"]
    output = Path("导出") / "手册"
    calls: list[tuple[list[Path], Path]] = []

    def build_handbook(source_paths: list[Path], destination: Path) -> None:
        calls.append((source_paths, destination))

    def reject_prompt(prompt: str) -> str:
        pytest.fail("--yes must skip the confirmation prompt")

    monkeypatch.setattr(cli, "build_handbook", build_handbook)
    monkeypatch.setattr("builtins.input", reject_prompt)

    result = cli.main([
        "assemble", *(str(source) for source in sources), "--out", str(output), "--yes"
    ])

    assert result == 0
    assert calls == [(sources, output)]
    assert "已生成汇编手册" in capsys.readouterr().out


@pytest.mark.parametrize("answer", ["n", "", None])
def test_assemble_cli_cancellation_does_not_build(
    tmp_path: Path, monkeypatch, capsys, answer: str | None
) -> None:
    def decline(prompt: str) -> str:
        if answer is None:
            raise EOFError
        return answer

    monkeypatch.setattr("builtins.input", decline)
    monkeypatch.setattr(
        cli,
        "build_handbook",
        lambda *args: pytest.fail("cancelled assembly must not build"),
    )

    result = cli.main(["assemble", "章节.md", "--out", str(tmp_path / "手册.md")])

    assert result == 1
    assert "已取消汇编" in capsys.readouterr().out
    assert not (tmp_path / "手册.md").exists()


def test_assemble_cli_builds_real_markdown_with_ordered_links(tmp_path: Path, capsys) -> None:
    first = tmp_path / "第二章.md"
    second = tmp_path / "第一章.md"
    output = tmp_path / "交付" / "手册.md"
    first.write_text("# 接班\n\n[交班](第一章.md#检查清单)\n\n## 检查清单\n\n确认服务。\n", encoding="utf-8")
    second.write_text("# 交班\n\n## 检查清单\n\n记录交接。\n", encoding="utf-8")
    original_sources = [source.read_bytes() for source in [first, second]]

    result = cli.main(["assemble", str(first), str(second), "--out", str(output), "--yes"])

    assert result == 0
    assembled = output.read_text(encoding="utf-8")
    assert assembled.index("# 接班") < assembled.index("# 交班")
    decoded = unquote(assembled)
    assert "- [接班](#接班)" in decoded
    assert "- [交班](#交班)" in decoded
    assert "[交班](#检查清单-1)" in decoded
    assert [source.read_bytes() for source in [first, second]] == original_sources
    assert f"已生成汇编手册：{output}" in capsys.readouterr().out


def test_assemble_cli_without_stdin_cancels_without_creating_output(tmp_path: Path) -> None:
    source = tmp_path / "章节.md"
    source.write_text("# 接班\n\n确认服务。\n", encoding="utf-8")
    output = tmp_path / "交付" / "手册.md"

    result = subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "assemble", str(source), "--out", str(output)],
        stdin=subprocess.DEVNULL,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 1
    assert "已取消汇编" in result.stdout
    assert result.stderr == ""
    assert not output.parent.exists()


@pytest.mark.parametrize(
    "arguments",
    [["assemble"], ["assemble", "第一章.md"], ["assemble", "--out", "手册"]],
)
def test_assemble_cli_requires_sources_and_output(arguments: list[str], capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(arguments)

    assert result.value.code == 2
    assert "缺少必填参数" in capsys.readouterr().err


def test_assemble_cli_reports_build_errors_through_parser(monkeypatch, capsys) -> None:
    def fail_build(sources: list[Path], destination: Path) -> None:
        raise ValueError("Markdown 输入文件不存在：缺失.md")

    monkeypatch.setattr(cli, "build_handbook", fail_build)

    with pytest.raises(SystemExit) as result:
        cli.main(["assemble", "缺失.md", "--out", "手册", "--yes"])

    assert result.value.code == 2
    assert "错误：Markdown 输入文件不存在：缺失.md" in capsys.readouterr().err


def test_assemble_help_is_in_chinese(capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(["assemble", "--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：doc-forge assemble" in help_text
    assert "章节严格按照输入顺序排列" in help_text
    assert "--out 输出路径" in help_text
    assert "Markdown 文件输出路径" in help_text
    assert "--yes" in help_text


def test_slides_help_explains_offline_presenting_and_printing(capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(["slides", "--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：doc-forge slides" in help_text
    assert "<!-- notes: 讲者备注 -->" in help_text
    assert "演示稿/index.html" in help_text
    assert "输入页码跳转" in help_text
    assert "讲者备注在打印时自动隐藏" in help_text


@pytest.mark.parametrize("command", ["电子书", "epub"])
def test_epub_help_documents_chinese_output_options(command, capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main([command, "--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：doc-forge epub" in help_text
    assert "--title" in help_text and "--author" in help_text
    assert "--output 路径" in help_text
    assert "示例：doc-forge epub 文档目录" in help_text
    assert "doc-forge 电子书 第一章.md 第二章.md" in help_text
    assert "多个文件按命令行顺序编排" in help_text
    assert "本地图片" in help_text


def test_docx_help_documents_editable_export_options(capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(["docx", "--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：doc-forge docx" in help_text
    assert "可继续编辑的 DOCX" in help_text
    assert "--toc" in help_text and "--header 页眉" in help_text
    assert "本地图片" in help_text


def test_rename_heading_cli_previews_and_applies_changes(tmp_path: Path, monkeypatch, capsys) -> None:
    document = tmp_path / "guide.md"
    changes = [SimpleNamespace(
        path=Path("index.md"),
        before="[安装](guide.md#install)",
        after="[配置](guide.md#setup)",
    )]
    plan = SimpleNamespace(
        heading_line=7,
        old_anchor="install",
        new_anchor="setup",
        changes=changes,
        warnings=["存在无法自动验证的外部锚点链接。"],
    )
    plan_calls: list[tuple[Path, Path, str, str, int | None]] = []
    apply_calls: list[tuple[Path, object]] = []

    def make_plan(
        root: Path,
        target: Path,
        old_title: str,
        new_title: str,
        line: int | None = None,
    ) -> SimpleNamespace:
        plan_calls.append((root, target, old_title, new_title, line))
        return plan

    def apply_plan(root: Path, rename_plan: SimpleNamespace) -> None:
        apply_calls.append((root, rename_plan))

    monkeypatch.setattr(cli, "plan_rename_heading", make_plan)
    monkeypatch.setattr(cli, "apply_rename_heading", apply_plan)

    result = cli.main([
        "rename-heading", str(document), "安装", "配置", "--root", str(tmp_path), "--line", "7",
    ])

    preview = capsys.readouterr().out
    assert result == 0
    assert plan_calls == [(tmp_path.resolve(), document, "安装", "配置", 7)]
    assert apply_calls == []
    assert "预览模式未修改任何文件" in preview
    assert "guide.md" in preview and "标题行：7" in preview
    assert "原标题：安装" in preview and "新标题：配置" in preview
    assert "install → setup" in preview
    assert "index.md" in preview and "[安装](guide.md#install)" in preview
    assert "[配置](guide.md#setup)" in preview and "警告：" in preview
    assert "@@ -1 +1 @@" in preview

    result = cli.main([
        "rename-heading", str(document), "安装", "配置", "--root", str(tmp_path), "--apply",
    ])

    applied = capsys.readouterr().out
    assert result == 0
    assert apply_calls == [(tmp_path.resolve(), plan)]
    assert "已应用章节重命名" in applied


def test_rename_heading_ambiguous_title_lists_candidate_lines(tmp_path: Path, monkeypatch, capsys) -> None:
    error = cli.AmbiguousHeadingError("标题重复")
    error.candidate_lines = [3, 9]

    def make_plan(*args, **kwargs):
        raise error

    monkeypatch.setattr(cli, "plan_rename_heading", make_plan)

    result = cli.main(["rename-heading", "guide.md", "安装", "配置", "--root", str(tmp_path)])

    output = capsys.readouterr().out
    assert result == 2
    assert "原标题对应多个章节" in output
    assert "候选行号：3、9" in output


def test_split_chapters_cli_previews_without_writing(tmp_path: Path, monkeypatch, capsys) -> None:
    source = tmp_path / "guide.md"
    source.write_text("# Guide\n", encoding="utf-8")
    output = tmp_path / "chapters"
    plan = SimpleNamespace()
    plan_calls: list[tuple[Path, Path, int]] = []
    apply_calls: list[object] = []

    def make_plan(source_path: Path, output_path: Path, level: int) -> SimpleNamespace:
        plan_calls.append((source_path, output_path, level))
        return plan

    def apply_plan(split_plan: object) -> None:
        apply_calls.append(split_plan)
        output.mkdir()
        (output / "chapter.md").write_text("# Chapter\n", encoding="utf-8")

    monkeypatch.setattr(cli, "plan_split_chapters", make_plan)
    monkeypatch.setattr(cli, "render_split_preview", lambda split_plan: "第 1 章 → chapter.md\n")
    monkeypatch.setattr(cli, "apply_split_chapters", apply_plan)

    result = cli.main(["split-chapters", str(source), "--out", str(output)])

    preview = capsys.readouterr().out
    assert result == 0
    assert plan_calls == [(source.resolve(), output.resolve(), 2)]
    assert apply_calls == []
    assert not output.exists()
    assert "拆分来源：" in preview and "输出目录：" in preview
    assert "第 1 章 → chapter.md" in preview
    assert "预览模式未修改任何文件" in preview


def test_split_chapters_cli_applies_with_requested_level(tmp_path: Path, monkeypatch, capsys) -> None:
    source = tmp_path / "guide.md"
    source.write_text("# Guide\n", encoding="utf-8")
    output = tmp_path / "chapters"
    plan = SimpleNamespace()
    plan_calls: list[tuple[Path, Path, int]] = []
    apply_calls: list[object] = []

    def make_plan(source_path: Path, output_path: Path, level: int) -> SimpleNamespace:
        plan_calls.append((source_path, output_path, level))
        return plan

    def apply_plan(split_plan: object) -> None:
        apply_calls.append(split_plan)
        output.mkdir()
        (output / "chapter.md").write_text("# Chapter\n", encoding="utf-8")

    monkeypatch.setattr(cli, "plan_split_chapters", make_plan)
    monkeypatch.setattr(cli, "render_split_preview", lambda split_plan: "第 1 章 → chapter.md\n")
    monkeypatch.setattr(cli, "apply_split_chapters", apply_plan)

    result = cli.main([
        "split-chapters", str(source), "--out", str(output), "--level", "3", "--apply",
    ])

    applied = capsys.readouterr().out
    assert result == 0
    assert plan_calls == [(source.resolve(), output.resolve(), 3)]
    assert apply_calls == [plan]
    assert (output / "chapter.md").read_text(encoding="utf-8") == "# Chapter\n"
    assert "已写入拆分章节：" in applied


def test_split_chapters_help_documents_level_collision_and_move_difference(capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(["split-chapters", "--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：doc-forge split-chapters SOURCE --out DIR" in help_text
    assert "--level N" in help_text and "默认：2" in help_text
    assert "已有同名目标文件时拒绝覆盖" in help_text
    assert "与 move-doc 不同" in help_text


def test_split_chapters_cli_reports_planning_error(tmp_path: Path, monkeypatch, capsys) -> None:
    def make_plan(*args, **kwargs):
        raise ValueError("源文件不存在")

    monkeypatch.setattr(cli, "plan_split_chapters", make_plan)

    with pytest.raises(SystemExit) as result:
        cli.main([
            "split-chapters", str(tmp_path / "missing.md"), "--out", str(tmp_path / "chapters"),
        ])

    assert result.value.code == 2
    assert "源文件不存在" in capsys.readouterr().err


def test_move_doc_help_documents_preview_apply_and_root(capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(["move-doc", "--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：doc-forge move-doc" in help_text
    assert "默认只预览" in help_text
    assert "--root 文档目录" in help_text
    assert "--apply" in help_text and "执行移动并离线检查链接" in help_text
    assert "目标已存在时拒绝覆盖" in help_text


def test_move_doc_cli_previews_by_default_and_audits_after_apply(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    root = tmp_path / "手册"
    root.mkdir()
    source = Path("草稿/旧稿.md")
    destination = Path("指南/新稿.md")
    plan = object()
    plan_calls: list[tuple[Path, Path, Path]] = []
    apply_calls: list[object] = []
    audit_calls: list[tuple[Path, bool]] = []
    audit_results: list[object] = []

    def make_plan(root_path: Path, source_path: Path, target_path: Path) -> object:
        plan_calls.append((root_path, source_path, target_path))
        return plan

    def scan(root_path: Path, *, check_web: bool) -> list[object]:
        audit_calls.append((root_path, check_web))
        return audit_results

    monkeypatch.setattr(cli, "plan_move", make_plan)
    monkeypatch.setattr(cli, "render_move_preview", lambda move_plan: "移动预览\n")
    monkeypatch.setattr(cli, "apply_move", apply_calls.append)
    monkeypatch.setattr(cli, "scan_links", scan)
    monkeypatch.setattr(cli, "render_link_audit_terminal", lambda issues: "离线检查结果\n")
    arguments = ["move-doc", str(source), str(destination), "--root", str(root)]

    result = cli.main(arguments)

    preview = capsys.readouterr().out
    assert result == 0
    assert plan_calls == [(root.resolve(), source, destination)]
    assert apply_calls == []
    assert audit_calls == []
    assert "移动预览" in preview and "预览模式未修改任何文件" in preview

    result = cli.main([*arguments, "--apply"])

    applied = capsys.readouterr().out
    assert result == 0
    assert plan_calls[-1] == (root.resolve(), source, destination)
    assert apply_calls == [plan]
    assert audit_calls == [(root.resolve(), False)]
    assert "已完成移动，开始离线检查链接" in applied and "离线检查结果" in applied

    audit_results.append(SimpleNamespace(reason="失效链接"))
    assert cli.main([*arguments, "--apply"]) == 1


def test_rename_heading_help_is_in_chinese(capsys) -> None:
    with pytest.raises(SystemExit) as result:
        cli.main(["rename-heading", "--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "用法：doc-forge rename-heading" in help_text
    assert "文档" in help_text and "原章节" in help_text and "新标题" in help_text
    assert "--root 文档目录" in help_text
    assert "--line 行号" in help_text
    assert "--apply" in help_text and "仅预览" in help_text
