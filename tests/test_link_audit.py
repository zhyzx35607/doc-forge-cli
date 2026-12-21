from __future__ import annotations

import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import quote, unquote

import pytest

from doc_forge.link_audit import (
    LinkIssue,
    parse_markdown_links,
    render_html,
    render_json,
    render_markdown,
    render_terminal,
    scan_links,
)


def _json_issues(report: str) -> list[dict[str, object]]:
    payload = json.loads(report)
    if isinstance(payload, dict):
        issues = payload.get("issues")
    else:
        issues = payload

    assert isinstance(issues, list)
    assert all(isinstance(issue, dict) for issue in issues)
    return issues


def test_markdown_link_parser_ignores_html_attributes_and_escaped_backticks() -> None:
    text = (
        '前文 <span title="x > [伪链接](old.md)"></span> [真实链接](old.md)\n'
        r"\` [转义反引号后的链接](old.md) ` 后续文字"
    )

    links = parse_markdown_links(text)

    assert [link.url for link in links] == ["old.md", "old.md"]
    assert [
        (link.start, link.end, text[link.start : link.end]) for link in links
    ] == [
        (
            text.index("old.md", text.index("[真实链接]")),
            text.index("old.md", text.index("[真实链接]")) + 6,
            "old.md",
        ),
        (
            text.index("old.md", text.index("[转义反引号后的链接]")),
            text.index("old.md", text.index("[转义反引号后的链接]")) + 6,
            "old.md",
        ),
    ]
    assert [link.text for link in links] == ["真实链接", "转义反引号后的链接"]


def test_markdown_link_parser_matches_code_span_delimiter_length() -> None:
    text = "`code `` [忽略](inside.md) ` [识别](outside.md)"

    links = parse_markdown_links(text)

    assert [(link.url, text[link.start : link.end]) for link in links] == [
        ("outside.md", "outside.md")
    ]


def test_markdown_link_parser_extracts_plain_formatted_image_alt_text() -> None:
    links = parse_markdown_links("![**粗体** `代码`](图.png)")

    assert [(link.url, link.text) for link in links] == [("%E5%9B%BE.png", "粗体 代码")]


def test_markdown_link_parser_keeps_empty_destinations() -> None:
    links = parse_markdown_links("[本页]() ![本页图片]()")

    assert [(link.url, link.is_image, link.parse_error, link.text) for link in links] == [
        ("", False, False, "本页"),
        ("", True, False, "本页图片"),
    ]


def test_markdown_link_parser_tracks_lf_crlf_and_lone_cr_line_endings() -> None:
    text = "[第一](first.md)\r\n[损坏](bad target.md)\r[第三](third.md)\n"

    links = parse_markdown_links(text, include_malformed=True)

    assert [(link.url, link.line, link.parse_error) for link in links] == [
        ("first.md", 1, False),
        ("bad target.md", 2, True),
        ("third.md", 3, False),
    ]
    assert [text[link.start : link.end] for link in links] == [
        "first.md",
        "bad target.md",
        "third.md",
    ]


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize(
    ("container", "prefix"),
    [
        ("", "> "),
        ("- Outer list item\n  - Inner list item\n\n", "    > > "),
    ],
    ids=["blockquote", "nested-list-blockquotes"],
)
def test_markdown_link_parser_preserves_multiline_container_destinations(
    container: str, prefix: str, newline: str
) -> None:
    body = (
        "[Quoted manual](\n"
        "  docs/guide%20book.md?view=full#setup\n"
        ")\n"
        "\n"
        "![Quoted map](\n"
        "  assets/room%20map.svg?raw=3#quoted\n"
        ")\n"
        "\n"
        "`[Inline decoy](ignored-inline.md) ![Inline decoy](ignored-inline.svg)`\n"
        "\n"
        "```markdown\n"
        "[Fenced decoy](\n"
        "  ignored-fenced.md?view=full#fake\n"
        ")\n"
        "![Fenced decoy](\n"
        "  ignored-fenced.svg?raw=1#fake\n"
        ")\n"
        "```\n"
    )
    prefixed_body = "".join(prefix + line for line in body.splitlines(keepends=True))
    text = ("前文\n\n" + container + prefixed_body).replace("\n", newline)

    links = parse_markdown_links(text)

    expected = [
        ("docs/guide%20book.md?view=full#setup", False, "Quoted manual"),
        ("assets/room%20map.svg?raw=3#quoted", True, "Quoted map"),
    ]
    assert [(link.url, link.is_image, link.parse_error, link.text) for link in links] == [
        (url, is_image, False, label) for url, is_image, label in expected
    ]
    expected_spans = []
    for url, _, _ in expected:
        start = text.index(url)
        expected_spans.append((start, start + len(url), text[:start].count("\n") + 1))
    assert [(link.start, link.end, link.line) for link in links] == expected_spans
    assert [text[link.start : link.end] for link in links] == [
        url for url, _, _ in expected
    ]


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize(
    ("container", "prefix"),
    [
        ("", "> "),
        ("- Outer list item\n  - Inner list item\n\n", "    > > "),
    ],
    ids=["blockquote", "nested-list-blockquotes"],
)
def test_markdown_link_parser_tracks_multiline_container_reference_spans(
    container: str, prefix: str, newline: str
) -> None:
    body = (
        "[manual]:\n"
        "  docs/guide%20book.md?view=full#setup\n"
        "\n"
        "[map]:\n"
        "  assets/room%20map.svg?raw=3#quoted\n"
        "\n"
        "[Quoted manual][manual]\n"
        "![Quoted map][map]\n"
    )
    prefixed_body = "".join(prefix + line for line in body.splitlines(keepends=True))
    text = ("前文\n\n" + container + prefixed_body).replace("\n", newline)

    links = parse_markdown_links(text)

    expected = [
        ("docs/guide%20book.md?view=full#setup", False, "Quoted manual"),
        ("assets/room%20map.svg?raw=3#quoted", True, "Quoted map"),
    ]
    assert [(link.url, link.is_image, link.parse_error, link.text) for link in links] == [
        (url, is_image, False, label) for url, is_image, label in expected
    ]
    expected_spans = []
    for url, _, _ in expected:
        start = text.index(url)
        expected_spans.append((start, start + len(url), text[:start].count("\n") + 1))
    assert [(link.start, link.end, link.line) for link in links] == expected_spans
    assert [text[link.start : link.end] for link in links] == [
        url for url, _, _ in expected
    ]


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
    assert "失效链接" in output
    assert "missing.md" in output

    markdown_report = report.read_text(encoding="utf-8")
    assert markdown_report.startswith("# Markdown 链接检查报告")
    assert "| `index.md` | 4 | 失效链接 | `missing.md` | 失效 | 目标文件不存在 |" in markdown_report
    assert "example.invalid" not in markdown_report


def test_link_commands_check_web_only_with_link_audit_check_web(tmp_path: Path) -> None:
    requests: list[str] = []

    class MissingPageHandler(BaseHTTPRequestHandler):
        def do_HEAD(self) -> None:
            requests.append(self.path)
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

        default_result = subprocess.run(
            ["doc-forge", "link-audit", str(source), "--format", "json"],
            text=True,
            capture_output=True,
            check=False,
        )

        assert default_result.returncode == 0, default_result.stdout + default_result.stderr
        assert json.loads(default_result.stdout) == []
        assert requests == []

        local_result = subprocess.run(
            [sys.executable, "-m", "doc_forge", "check-links", str(source)],
            text=True,
            capture_output=True,
            check=False,
        )

        assert local_result.returncode == 0, local_result.stdout + local_result.stderr
        assert "外部 URL 未检查" in local_result.stdout
        assert requests == []

        web_result = subprocess.run(
            ["doc-forge", "link-audit", str(source), "--check-web"],
            text=True,
            capture_output=True,
            check=False,
        )

        assert web_result.returncode == 1, web_result.stdout + web_result.stderr
        assert "index.md:1" in web_result.stdout
        assert "HTTP 状态码 404" in web_result.stdout
        assert requests == ["/missing"]
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=2)


def test_link_audit_cli_checks_one_file_or_recurses_into_subdirectories(tmp_path: Path) -> None:
    guides = tmp_path / "guides"
    guides.mkdir()
    (guides / "target.mdown").write_text("# 安装\n[失效](sibling.md)\n", encoding="utf-8")
    index = guides / "index.markdown"
    index.write_text(
        "# 概览\n"
        "[文内](#概览) [跨文档](target.mdown#安装)\n"
        "[多行](\n"
        "  #缺少小节)\n"
        "[![图](缺图.png)](\n"
        "  target.mdown#不存在)\n"
        "[首次][ref] [再次][ref]\n"
        "`[忽略](inline.md)`\n"
        "```md\n[忽略](fence.md)\n```\n\n"
        "[ref]:\n  缺少.md\n\n"
        "当数量 < 10 时，参阅\n[说明](说明.md)\n否则数量 > 9。\n",
        encoding="utf-8",
    )

    single = subprocess.run(
        ["doc-forge", "link-audit", str(index), "--format", "json"],
        text=True,
        capture_output=True,
        check=False,
    )
    assert single.returncode == 1, single.stdout + single.stderr
    results = _json_issues(single.stdout)
    assert {row["path"] for row in results} == {index.name}
    assert [(row["line"], unquote(str(row["url"])), row["reason"]) for row in results] == [
        (2, "#概览", None),
        (2, "target.mdown#安装", None),
        (4, "#缺少小节", "标题锚点不存在"),
        (5, "缺图.png", "目标文件不存在"),
        (6, "target.mdown#不存在", "标题锚点不存在"),
        (14, "缺少.md", "目标文件不存在"),
        (17, "说明.md", "目标文件不存在"),
    ]

    directory = subprocess.run(
        ["doc-forge", "link-audit", str(tmp_path), "--format", "json"],
        text=True,
        capture_output=True,
        check=False,
    )
    assert directory.returncode == 1, directory.stdout + directory.stderr
    directory_results = _json_issues(directory.stdout)
    assert [
        (row["path"], row["line"], unquote(str(row["url"])), row["reason"])
        for row in directory_results
    ] == [
        ("guides/index.markdown", 2, "#概览", None),
        ("guides/index.markdown", 2, "target.mdown#安装", None),
        ("guides/index.markdown", 4, "#缺少小节", "标题锚点不存在"),
        ("guides/index.markdown", 5, "缺图.png", "目标文件不存在"),
        ("guides/index.markdown", 6, "target.mdown#不存在", "标题锚点不存在"),
        ("guides/index.markdown", 14, "缺少.md", "目标文件不存在"),
        ("guides/index.markdown", 17, "说明.md", "目标文件不存在"),
        ("guides/target.mdown", 2, "sibling.md", "目标文件不存在"),
    ]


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

    issues = scan_links(source)

    assert [(issue.path, issue.line, issue.url) for issue in issues] == [
        ("index.md", 7, "guides/missing.md"),
        ("index.md", 8, "guides/target.md#not-present"),
    ]
    assert [issue.reason for issue in issues] == ["目标文件不存在", "标题锚点不存在"]


def test_link_audit_reports_unparseable_targets_and_ignores_code_blocks_and_external_links(
    tmp_path: Path,
) -> None:
    source = tmp_path / "docs"
    source.mkdir()
    (source / "index.md").write_text(
        "# 链接检查\n\n"
        "[无法解析的目标](broken target.md)\n"
        "[外部链接](https://example.invalid/page)\n\n"
        "```markdown\n"
        "[代码示例中的链接](missing.md)\n"
        "```\n",
        encoding="utf-8",
    )

    issues = scan_links(source)

    assert [(issue.path, issue.line, issue.url, issue.reason) for issue in issues] == [
        ("index.md", 3, "broken target.md", "链接目标无法解析")
    ]
    assert issues[0].raw_url == "broken target.md"


@pytest.mark.parametrize(
    ("raw_url", "url", "display_target"),
    [
        (
            "missing%20file.md",
            "missing%20file.md",
            "missing file.md（原始链接：missing%20file.md）",
        ),
        (
            "missing%2520file.md",
            "missing%2520file.md",
            "missing%20file.md（原始链接：missing%2520file.md）",
        ),
        ("缺失文件.md", quote("缺失文件.md"), "缺失文件.md"),
        (
            "缺失%20文件.md",
            quote("缺失 文件.md"),
            "缺失 文件.md（原始链接：缺失%20文件.md）",
        ),
        (
            r"missing\(file\).md",
            "missing(file).md",
            r"missing(file).md（原始链接：missing\(file\).md）",
        ),
        (
            "missing&amp;file.md",
            "missing&file.md",
            "missing&file.md（原始链接：missing&amp;file.md）",
        ),
    ],
)
def test_link_audit_preserves_original_targets_in_terminal(
    tmp_path: Path, raw_url: str, url: str, display_target: str
) -> None:
    source = tmp_path / "index.md"
    original = f"# 链接检查\n\n[文档]({raw_url})\n".encode("utf-8")
    source.write_bytes(original)

    issues = scan_links(source)

    assert [(issue.line, issue.url, issue.raw_url) for issue in issues] == [(3, url, raw_url)]
    assert render_terminal(issues).splitlines() == [
        "链接检查完成，发现 1 个失效链接。",
        f"index.md:3  文档 → {display_target}  目标文件不存在",
    ]
    canonical_issue = LinkIssue("index.md", 3, url, "目标文件不存在", "文档")
    assert render_json(issues) == render_json([canonical_issue])
    assert render_html(issues) == render_html([canonical_issue])
    assert source.read_bytes() == original


@pytest.mark.parametrize(
    ("url", "raw_url", "display_target"),
    [
        (
            "missing%20file.md",
            None,
            "missing file.md（原始链接：missing%20file.md）",
        ),
        ("missing%0Afile.md", None, "missing%0Afile.md"),
        (
            "missing%1Bfile.md",
            "missing\x1bfile.md",
            r"missing%1Bfile.md（原始链接：'missing\x1bfile.md'）",
        ),
        ("missing\nfile.md", None, r"'missing\nfile.md'"),
    ],
)
def test_link_audit_terminal_fallback_and_control_character_safety(
    url: str, raw_url: str | None, display_target: str
) -> None:
    issue = LinkIssue("index.md", 2, url, "目标文件不存在", "坏\n链接", raw_url)

    assert render_terminal([issue]).splitlines() == [
        "链接检查完成，发现 1 个失效链接。",
        f"index.md:2  '坏\\n链接' → {display_target}  目标文件不存在",
    ]


def test_link_audit_preserves_original_reference_definition_target(tmp_path: Path) -> None:
    source = tmp_path / "index.md"
    source.write_text(
        '[首次][ref]\n[再次][ref]\n\n[ref]:\n  <缺失%20文件.md> "说明"\n',
        encoding="utf-8",
    )

    issues = scan_links(source)

    assert [(issue.line, issue.url, issue.raw_url, issue.text) for issue in issues] == [
        (5, quote("缺失 文件.md"), "缺失%20文件.md", "首次")
    ]
    assert render_terminal(issues).splitlines() == [
        "链接检查完成，发现 1 个失效链接。",
        "index.md:5  首次 → 缺失 文件.md（原始链接：缺失%20文件.md）  目标文件不存在",
    ]


def test_check_links_cli_preserves_original_targets_without_modifying_source(tmp_path: Path) -> None:
    source = tmp_path / "index.md"
    original = "# 链接检查\n\n[文档](missing%20file.md)\n".encode("utf-8")
    source.write_bytes(original)

    result = subprocess.run(
        [sys.executable, "-B", "-m", "doc_forge", "check-links", str(source)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines() == [
        "链接检查完成，发现 1 个失效链接。",
        "index.md:3  文档 → missing file.md（原始链接：missing%20file.md）  目标文件不存在",
        "外部 URL 未检查。",
    ]
    assert result.stderr == ""
    assert source.read_bytes() == original


def test_link_audit_decodes_unicode_paths_and_anchors_with_queries(tmp_path: Path) -> None:
    source = tmp_path / "docs"
    source.mkdir()
    target_name = "安装 指南.md"
    (source / target_name).write_text("# 安装步骤\n", encoding="utf-8")
    target_url = f"{quote(target_name)}?view=full"
    target_anchor = quote("安装步骤")
    local_anchor = quote("本页说明")
    missing_anchor = quote("缺少小节")
    (source / "index.md").write_text(
        "# 本页说明\n\n"
        f"[有效跨文档锚点]({target_url}#{target_anchor})\n"
        f"[有效文内锚点](?view=compact#{local_anchor})\n"
        f"[失效跨文档锚点]({target_url}#{missing_anchor})\n"
        f"[失效文内锚点](?view=compact#{missing_anchor})\n",
        encoding="utf-8",
    )

    issues = scan_links(source)

    assert [(issue.path, issue.line, issue.url, issue.reason) for issue in issues] == [
        ("index.md", 5, f"{target_url}#{missing_anchor}", "标题锚点不存在"),
        ("index.md", 6, f"?view=compact#{missing_anchor}", "标题锚点不存在"),
    ]


def test_link_audit_does_not_parse_directories_as_markdown_targets(tmp_path: Path) -> None:
    source = tmp_path / "docs"
    source.mkdir()
    (source / "target.md").mkdir()
    (source / "book").mkdir()
    (source / "index.md").write_text(
        "[directory with anchor](target.md#heading)\n"
        "[directory](book/)\n",
        encoding="utf-8",
    )

    assert scan_links(source) == []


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
    assert issues[0]["text"] == ""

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


def test_link_audit_markdown_report_escapes_link_text_html() -> None:
    report = render_markdown(
        [LinkIssue("index.md", 1, "missing.md", "目标文件不存在", "<img src=x>")]
    )

    assert "&lt;img src=x&gt;" in report
    assert "<img src=x>" not in report


def test_link_audit_deduplicates_repeated_reference_links(tmp_path: Path) -> None:
    source = tmp_path / "docs"
    source.mkdir()
    (source / "index.md").write_text(
        "[首次][ref] [再次][ref]\n\n[ref]: missing.md\n", encoding="utf-8"
    )

    issues = scan_links(source)

    assert [(issue.url, issue.text) for issue in issues] == [("missing.md", "首次")]


def test_link_audit_cli_json_output_only_failed_and_exit_codes(tmp_path: Path) -> None:
    source = tmp_path / "docs"
    source.mkdir()
    (source / "target.md").write_text("# Target\n", encoding="utf-8")
    (source / "index.md").write_text(
        "[valid](target.md)\n[broken](missing.md)\n",
        encoding="utf-8",
    )

    default_result = subprocess.run(
        [
            "doc-forge",
            "link-audit",
            str(source),
            "--format",
            "json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert default_result.returncode == 1, default_result.stdout + default_result.stderr
    all_results = _json_issues(default_result.stdout)
    assert [(result["url"], result["reason"]) for result in all_results] == [
        ("target.md", None),
        ("missing.md", "目标文件不存在"),
    ]

    result = subprocess.run(
        [
            "doc-forge",
            "link-audit",
            str(source),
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
    assert failed_issues[0]["text"] == "broken"
    assert failed_issues[0]["url"] == "missing.md"

    json_output = tmp_path / "link-audit.json"
    file_result = subprocess.run(
        [
            "doc-forge",
            "link-audit",
            str(source),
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
    assert file_result.stdout == ""
    assert file_result.stderr.strip() == (
        f"已写入 json 链接检查报告：{json_output.resolve()}"
    )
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
    assert "<table" in html_report.lower()
    assert "target.md" in html_report
    assert "有效" in html_report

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
            "text": "缺失文件",
            "url": "guides/missing.md",
            "reason": "目标文件不存在",
        },
        {
            "path": "index.md",
            "line": 6,
            "text": "失效锚点",
            "url": "guides/guide.md#%E4%B8%8D%E5%AD%98%E5%9C%A8%E7%9A%84%E5%B0%8F%E8%8A%82",
            "reason": "标题锚点不存在",
        },
    ]
    json_report = (tmp_path / "link-audit.json").read_text(encoding="utf-8")
    assert _json_issues(json_report) == expected_issues
    assert "发现 2 个失效链接" in html_report
    assert all(issue["url"] in html_report for issue in expected_issues)
    assert all(issue["reason"] in html_report for issue in expected_issues)
    assert all(issue["text"] in html_report for issue in expected_issues)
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
