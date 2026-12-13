from __future__ import annotations

import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from doc_forge.link_audit import LinkIssue, render_html, render_json, scan_links


def _json_issues(report: str) -> list[dict[str, object]]:
    payload = json.loads(report)
    if isinstance(payload, dict):
        issues = payload.get("issues")
    else:
        issues = payload

    assert isinstance(issues, list)
    assert all(isinstance(issue, dict) for issue in issues)
    return issues


def test_link_audit_reports_broken_relative_link_and_exports_chinese_report(
    tmp_path: Path,
) -> None:
    source = tmp_path / "文档"
    source.mkdir()
    (source / "target.md").write_text("# 有效目标\n", encoding="utf-8")
    (source / "index.md").write_text(
        "# 链接清单\n\n"
        "[有效链接](target.md)\n"
        "[失效链接](missing.md)\n"
        "[网页链接](https://example.invalid/page)\n",
        encoding="utf-8",
    )
    report = tmp_path / "检查报告.md"

    result = subprocess.run(
        [
            "doc-forge",
            "link-audit",
            str(source),
            "--skip-web",
            "--report",
            str(report),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 1, result.stdout + result.stderr
    output = result.stdout + result.stderr
    assert "发现 1 个失效链接" in output
    assert "index.md:4" in output
    assert "missing.md" in output

    markdown_report = report.read_text(encoding="utf-8")
    assert markdown_report.startswith("# Markdown 链接检查报告")
    assert "| `index.md` | 4 | `missing.md` |" in markdown_report
    assert "example.invalid" not in markdown_report


def test_link_audit_checks_web_links_against_an_http_server(tmp_path: Path) -> None:
    class MissingPageHandler(BaseHTTPRequestHandler):
        def do_HEAD(self) -> None:
            self.send_response(404)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = HTTPServer(("localhost", 0), MissingPageHandler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    try:
        source = tmp_path / "文档"
        source.mkdir()
        (source / "index.md").write_text(
            f"[网页链接](http://localhost:{server.server_port}/missing)\n",
            encoding="utf-8",
        )

        result = subprocess.run(
            ["doc-forge", "link-audit", str(source)],
            text=True,
            capture_output=True,
            check=False,
        )

        assert result.returncode == 1, result.stdout + result.stderr
        assert "index.md:1" in result.stdout
        assert "HTTP 状态码 404" in result.stdout
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=2)


def test_link_audit_checks_relative_files_and_heading_anchors(tmp_path: Path) -> None:
    source = tmp_path / "docs"
    (source / "guides").mkdir(parents=True)
    (source / "guides" / "target.md").write_text(
        "# Overview\n\n## Usage Guide\n\n## Usage Guide\n",
        encoding="utf-8",
    )
    (source / "index.md").write_text(
        "# Link audit fixture\n\n"
        "[valid file](guides/target.md)\n"
        "[valid anchor](guides/target.md#usage-guide)\n"
        "[valid duplicate anchor](guides/target.md#usage-guide-1)\n"
        "[valid local anchor](#link-audit-fixture)\n"
        "[missing file](guides/missing.md)\n"
        "[missing anchor](guides/target.md#not-present)\n",
        encoding="utf-8",
    )

    issues = scan_links(source, check_web=False)

    assert [(issue.path, issue.line, issue.url) for issue in issues] == [
        ("index.md", 7, "guides/missing.md"),
        ("index.md", 8, "guides/target.md#not-present"),
    ]
    assert [issue.reason for issue in issues] == ["目标文件不存在", "标题锚点不存在"]


def test_link_audit_renders_json_and_html_reports() -> None:
    issue = LinkIssue(
        "guide&ref.md",
        7,
        "missing.md?x=1&y=2",
        "目标文件不存在",
    )

    json_report = render_json([issue])
    issues = _json_issues(json_report)
    assert len(issues) == 1
    assert issues[0]["path"] == "guide&ref.md"
    assert issues[0]["line"] == 7
    assert issues[0]["url"] == "missing.md?x=1&y=2"
    assert issues[0]["reason"] == "目标文件不存在"

    html_report = render_html([issue])
    assert "<table" in html_report.lower()
    assert "guide&amp;ref.md" in html_report
    assert "missing.md?x=1&amp;y=2" in html_report
    assert "目标文件不存在" in html_report

    escaped_report = render_html(
        [LinkIssue('<img src="x">', 1, "<script>alert(1)</script>", "<broken>")]
    )
    assert "&lt;img src=&quot;x&quot;&gt;" in escaped_report
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in escaped_report
    assert "&lt;broken&gt;" in escaped_report


def test_link_audit_cli_json_output_only_failed_and_exit_codes(tmp_path: Path) -> None:
    source = tmp_path / "docs"
    source.mkdir()
    (source / "target.md").write_text("# Target\n", encoding="utf-8")
    (source / "index.md").write_text(
        "[valid](target.md)\n[broken](missing.md)\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            "doc-forge",
            "link-audit",
            str(source),
            "--skip-web",
            "--format",
            "json",
            "--only-failed",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 1, result.stdout + result.stderr
    failed_issues = _json_issues(result.stdout)
    assert len(failed_issues) == 1
    assert failed_issues[0]["path"] == "index.md"
    assert failed_issues[0]["line"] == 2
    assert failed_issues[0]["url"] == "missing.md"

    json_output = tmp_path / "link-audit.json"
    file_result = subprocess.run(
        [
            "doc-forge",
            "link-audit",
            str(source),
            "--skip-web",
            "--format",
            "json",
            "--output",
            str(json_output),
            "--only-failed",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert file_result.returncode == 1, file_result.stdout + file_result.stderr
    saved_issues = _json_issues(json_output.read_text(encoding="utf-8"))
    assert saved_issues == failed_issues


def test_link_audit_cli_writes_html_and_returns_zero_for_valid_links(
    tmp_path: Path,
) -> None:
    source = tmp_path / "docs"
    source.mkdir()
    (source / "target.md").write_text("# Target\n", encoding="utf-8")
    (source / "index.md").write_text("[valid](target.md)\n", encoding="utf-8")

    html_output = tmp_path / "link-audit.html"
    html_result = subprocess.run(
        [
            "doc-forge",
            "link-audit",
            str(source),
            "--skip-web",
            "--format",
            "html",
            "--output",
            str(html_output),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert html_result.returncode == 0, html_result.stdout + html_result.stderr
    html_report = html_output.read_text(encoding="utf-8")
    assert "<html" in html_report.lower()
    assert "未发现失效链接" in html_report

    json_result = subprocess.run(
        [
            "doc-forge",
            "link-audit",
            str(source),
            "--skip-web",
            "--format",
            "json",
            "--only-failed",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert json_result.returncode == 0, json_result.stdout + json_result.stderr
    assert _json_issues(json_result.stdout) == []


def test_link_audit_cli_writes_failed_html_and_json_then_passes_after_repairs(
    tmp_path: Path,
) -> None:
    source = tmp_path / "docs"
    guides = source / "guides"
    guides.mkdir(parents=True)
    (guides / "guide.md").write_text("# 指南\n\n## 恢复流程\n", encoding="utf-8")
    index = source / "index.md"
    index.write_text(
        "# 链接检查演练\n\n"
        "[有效文件](guides/guide.md)\n"
        "[有效锚点](guides/guide.md#恢复流程)\n"
        "[缺失文件](guides/missing.md)\n"
        "[失效锚点](guides/guide.md#不存在的小节)\n",
        encoding="utf-8",
    )

    def run_report(format: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                "doc-forge",
                "link-audit",
                str(source),
                "--skip-web",
                "--only-failed",
                "--format",
                format,
                "--output",
                str(tmp_path / f"link-audit.{format}"),
            ],
            text=True,
            capture_output=True,
            check=False,
        )

    html_result = run_report("html")
    json_result = run_report("json")
    assert html_result.returncode == 1, html_result.stdout + html_result.stderr
    assert json_result.returncode == 1, json_result.stdout + json_result.stderr

    html_report = (tmp_path / "link-audit.html").read_text(encoding="utf-8")
    expected_issues = [
        {
            "path": "index.md",
            "line": 5,
            "url": "guides/missing.md",
            "reason": "目标文件不存在",
        },
        {
            "path": "index.md",
            "line": 6,
            "url": "guides/guide.md#%E4%B8%8D%E5%AD%98%E5%9C%A8%E7%9A%84%E5%B0%8F%E8%8A%82",
            "reason": "标题锚点不存在",
        },
    ]
    json_report = (tmp_path / "link-audit.json").read_text(encoding="utf-8")
    assert _json_issues(json_report) == expected_issues
    assert "发现 2 个失效链接" in html_report
    assert all(issue["url"] in html_report for issue in expected_issues)
    assert all(issue["reason"] in html_report for issue in expected_issues)
    assert "有效文件" not in html_report
    assert "有效锚点" not in html_report

    index.write_text(
        index.read_text(encoding="utf-8")
        .replace("guides/missing.md", "guides/guide.md")
        .replace("guides/guide.md#不存在的小节", "guides/guide.md#恢复流程"),
        encoding="utf-8",
    )
    repaired_html_result = run_report("html")
    repaired_json_result = run_report("json")
    assert repaired_html_result.returncode == 0, (
        repaired_html_result.stdout + repaired_html_result.stderr
    )
    assert repaired_json_result.returncode == 0, (
        repaired_json_result.stdout + repaired_json_result.stderr
    )
    assert "未发现失效链接" in (tmp_path / "link-audit.html").read_text(encoding="utf-8")
    assert _json_issues((tmp_path / "link-audit.json").read_text(encoding="utf-8")) == []
