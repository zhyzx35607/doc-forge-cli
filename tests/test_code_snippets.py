from __future__ import annotations

from pathlib import Path

import pytest

from doc_forge.code_snippets import (
    SnippetSourceError,
    plan_sync,
    render_diff,
    write_sync,
)


def test_plan_preview_and_write_sync_full_source_with_longer_fence(tmp_path: Path) -> None:
    docs = tmp_path / "文档"
    source_dir = tmp_path / "代码"
    docs.mkdir()
    source_dir.mkdir()
    markdown = docs / "使用指南.md"
    source = source_dir / "示例.py"
    source_text = 'print("开始")\n```\nprint("`` also")'
    source.write_text(source_text, encoding="utf-8")
    original = (
        "# 指南\n\n前言保留。\n\n"
        '<!-- doc-forge:snippet path="../代码/示例.py" -->\n'
        "```python title=示例\n旧代码\n```\n\n"
        "结尾保留。\n"
    )
    markdown.write_text(original, encoding="utf-8")

    plan = plan_sync(markdown)

    assert plan.stale
    assert len(plan.statuses) == 1
    assert plan.statuses[0].source_path == source.resolve()
    assert plan.statuses[0].marker_line == 5
    assert plan.statuses[0].stale
    assert markdown.read_text(encoding="utf-8") == original
    assert plan.updated_text == (
        "# 指南\n\n前言保留。\n\n"
        '<!-- doc-forge:snippet path="../代码/示例.py" -->\n'
        "````python title=示例\n"
        'print("开始")\n```\nprint("`` also")\n'
        "````\n\n"
        "结尾保留。\n"
    )
    diff = render_diff(plan)
    assert "--- " in diff and "+++ " in diff
    assert "-旧代码" in diff
    assert '+print("`` also")' in diff

    write_sync(plan)
    assert markdown.read_text(encoding="utf-8") == plan.updated_text
    assert not plan_sync(markdown).stale


def test_plan_ignores_marker_text_inside_unmanaged_code_blocks(tmp_path: Path) -> None:
    markdown = tmp_path / "文档.md"
    markdown.write_text(
        "```markdown\n"
        '<!-- doc-forge:snippet path="missing.py" -->\n'
        "```\n",
        encoding="utf-8",
    )

    plan = plan_sync(markdown)

    assert plan.statuses == ()
    assert not plan.stale
    assert plan.diff == ""


def test_missing_source_error_points_to_marker_and_leaves_document_untouched(
    tmp_path: Path,
) -> None:
    markdown = tmp_path / "手册" / "指南.md"
    markdown.parent.mkdir()
    original = (
        "# 指南\n\n"
        '<!-- doc-forge:snippet path="../src/不存在.py" -->\n'
        "```python\n旧内容\n```\n"
    )
    markdown.write_text(original, encoding="utf-8")

    with pytest.raises(SnippetSourceError) as error:
        plan_sync(markdown)

    message = str(error.value)
    assert f"{markdown.resolve()}:3" in message
    assert "不存在.py" in message
    assert "请创建该文件或修正标记中的 path" in message
    assert markdown.read_text(encoding="utf-8") == original


def test_write_sync_rejects_document_edits_since_planning(tmp_path: Path) -> None:
    source = tmp_path / "example.py"
    markdown = tmp_path / "guide.md"
    source.write_text("print('source')\n", encoding="utf-8")
    markdown.write_text(
        '<!-- doc-forge:snippet path="example.py" -->\n'
        "```python\nold\n```\n",
        encoding="utf-8",
    )
    plan = plan_sync(markdown)
    markdown.write_text("# edited after preview\n", encoding="utf-8")

    with pytest.raises(ValueError, match="在生成同步计划后发生了变化"):
        write_sync(plan)

    assert markdown.read_text(encoding="utf-8") == "# edited after preview\n"


def test_sync_expands_tilde_fence_when_source_contains_a_closing_line(tmp_path: Path) -> None:
    source = tmp_path / "example.txt"
    markdown = tmp_path / "guide.md"
    source.write_text("before\n~~~\nafter\n", encoding="utf-8")
    markdown.write_text(
        '<!-- doc-forge:snippet path="example.txt" -->\n'
        "~~~text\nold\n~~~\n",
        encoding="utf-8",
    )

    plan = plan_sync(markdown)

    assert plan.updated_text == (
        '<!-- doc-forge:snippet path="example.txt" -->\n'
        "~~~~text\nbefore\n~~~\nafter\n~~~~\n"
    )


def test_sync_handles_multiple_blocks_empty_sources_and_unrelated_content(
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "src"
    source_dir.mkdir()
    plain_source = source_dir / "plain.txt"
    empty_source = source_dir / "empty.txt"
    plain_source.write_text("full source without final newline", encoding="utf-8")
    empty_source.write_text("", encoding="utf-8")
    markdown = tmp_path / "guide.md"
    original = (
        "# Title\n\nIntro remains.\n\n"
        "```text\nunmanaged block remains\n```\n\n"
        '<!-- doc-forge:snippet path="src/plain.txt" -->\n'
        "```text\nold\n```\n\n"
        "Between snippets remains.\n\n"
        '<!-- doc-forge:snippet path="src/empty.txt" -->\n'
        "```python\nold\n```\n\n"
        "End remains.\n"
    )
    markdown.write_text(original, encoding="utf-8")

    plan = plan_sync(markdown)

    assert [status.marker_line for status in plan.statuses] == [9, 16]
    assert all(status.stale for status in plan.statuses)
    assert plan.updated_text == (
        "# Title\n\nIntro remains.\n\n"
        "```text\nunmanaged block remains\n```\n\n"
        '<!-- doc-forge:snippet path="src/plain.txt" -->\n'
        "```text\nfull source without final newline\n```\n\n"
        "Between snippets remains.\n\n"
        '<!-- doc-forge:snippet path="src/empty.txt" -->\n'
        "```python\n```\n\n"
        "End remains.\n"
    )
