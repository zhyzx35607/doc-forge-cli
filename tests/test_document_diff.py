from __future__ import annotations

import subprocess
import sys
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def run_document_diff(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "document-diff", *arguments],
        cwd=REPOSITORY_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def make_document(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def changed_documents(tmp_path: Path) -> tuple[Path, Path]:
    old = make_document(
        tmp_path / "旧版" / "guide.md",
        "# 操作手册\n\n共同段落。\n\n修改前内容：旧流程使用铜钥匙。\n\n"
        "保留锚点一。\n\n删除内容：旧版专用说明。\n\n保留锚点二。\n\n结尾。\n",
    )
    new = make_document(
        tmp_path / "新版" / "guide.md",
        "# 操作手册\n\n共同段落。\n\n修改后内容：新流程使用蓝钥匙。\n\n"
        "保留锚点一。\n\n保留锚点二。\n\n新增内容：新版离线检查。\n\n结尾。\n",
    )
    return old, new


def test_document_diff_reports_paragraph_changes_and_markdown_sources(tmp_path: Path) -> None:
    old, new = changed_documents(tmp_path)

    terminal = run_document_diff(str(old), str(new))

    assert terminal.returncode == 0, terminal.stdout + terminal.stderr
    for expected in (
        "新增段落",
        "删除段落",
        "修改段落",
        "新增内容：新版离线检查",
        "删除内容：旧版专用说明",
        "修改前内容：旧流程使用铜钥匙",
        "修改后内容：新流程使用蓝钥匙",
        str(old),
        str(new),
    ):
        assert expected in terminal.stdout

    report_path = tmp_path / "差异报告.md"
    exported = run_document_diff(str(old), str(new), "--out", str(report_path))

    assert exported.returncode == 0, exported.stdout + exported.stderr
    assert "已导出 Markdown 差异报告" in exported.stdout
    report = report_path.read_text(encoding="utf-8")
    for expected in (
        "新增段落",
        "删除段落",
        "修改段落",
        "新增内容：新版离线检查",
        "删除内容：旧版专用说明",
        "修改前内容：旧流程使用铜钥匙",
        "修改后内容：新流程使用蓝钥匙",
        str(old),
        str(new),
    ):
        assert expected in report


def test_document_diff_explains_identical_documents(tmp_path: Path) -> None:
    old = make_document(tmp_path / "旧版.md", "# 同一份文档\n\n内容保持一致。\n")
    new = make_document(tmp_path / "新版.md", "# 同一份文档\n\n内容保持一致。\n")

    result = run_document_diff(str(old), str(new))

    assert result.returncode == 0, result.stdout + result.stderr
    output = result.stdout + result.stderr
    assert any(marker in output for marker in ("没有差异", "无差异", "内容相同", "未发现差异"))


def test_document_diff_missing_file_fails_with_actionable_message(tmp_path: Path) -> None:
    missing = tmp_path / "不存在.md"
    existing = make_document(tmp_path / "new.md", "# 新文档\n")

    result = run_document_diff(str(missing), str(existing))

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert str(missing) in output
    assert any(marker in output for marker in ("不存在", "未找到", "找不到", "not found", "does not exist"))


def test_document_diff_unsupported_file_fails_with_actionable_message(tmp_path: Path) -> None:
    unsupported = make_document(tmp_path / "input.xyz", "not a supported document\n")
    existing = make_document(tmp_path / "new.md", "# 新文档\n")

    result = run_document_diff(str(unsupported), str(existing))

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert str(unsupported) in output
    assert any(marker in output for marker in ("不支持", "仅支持", "支持的格式", "unsupported"))
