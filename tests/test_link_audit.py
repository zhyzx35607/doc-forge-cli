from __future__ import annotations

import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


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
