#!/usr/bin/env python3
"""使用真实 Git 标签验证发布说明生成、编辑和手册构建流程。"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

from create_release_notes_demo import create_demo_repository


ROOT = Path(__file__).resolve().parents[1]


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format: str, *_args: object) -> None:
        pass


def _command_prefix() -> list[str]:
    executable = shutil.which("doc-forge")
    if executable:
        return [executable]
    return [sys.executable, "-m", "doc_forge.cli"]


def run(command: list[str], *, cwd: Path = ROOT) -> str:
    result = subprocess.run(command, cwd=cwd, text=True, capture_output=True, check=False)
    if result.returncode:
        raise RuntimeError(f"命令执行失败：{' '.join(command)}\n{result.stderr}")
    return result.stdout


def open_release_page(site: Path, page_path: Path) -> None:
    handler = partial(_QuietHandler, directory=str(site))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        page = quote(page_path.as_posix(), safe="/@:+-._~")
        url = f"http://127.0.0.1:{server.server_address[1]}/{page}"
        with urlopen(url) as response:
            page = response.read().decode("utf-8")
            if response.status != 200 or "<h1" not in page:
                raise RuntimeError(f"无法打开已构建的发布说明页面：{url}")
            if "维护者补充：本次更新让读者可以离线检索手册。" not in page:
                raise RuntimeError("已构建页面没有包含人工补充的发布说明")
    finally:
        server.shutdown()
        server.server_close()


def main() -> None:
    scratch = ROOT / ".tmp"
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="doc-forge-release-smoke-", dir=scratch) as temporary:
        repository, source = create_demo_repository(Path(temporary) / "repository")
        output = source / "releases" / "v2.0.0.md"
        command = [
            *_command_prefix(),
            "release-notes",
            "--from",
            "v1.0.0",
            "--to",
            "v2.0.0",
            "--source",
            str(source),
            "--output",
            str(output),
        ]
        run(command)
        if not output.is_file():
            raise RuntimeError("release-notes 命令没有创建指定的 Markdown 页面")

        markdown = output.read_text(encoding="utf-8")
        for expected in (
            "功能：新增中文全文检索",
            "修复：空关键词不再导致崩溃",
            "重大变更：更新搜索索引格式",
            "优化：缩短首页首次加载时间",
            "文档：补充离线使用指南",
            "新增",
            "修复",
            "重大变更",
            "其他变更",
            "https://github.com/example/doc-forge-demo/commit/",
            "https://github.com/example/doc-forge-demo/issues/101",
            "https://github.com/example/doc-forge-demo/issues/102",
            "https://github.com/example/doc-forge-demo/issues/103",
        ):
            if expected not in markdown:
                raise RuntimeError(f"发布说明草稿缺少预期内容：{expected}")

        with output.open("a", encoding="utf-8") as draft:
            draft.write("\n\n## 发布说明\n\n维护者补充：本次更新让读者可以离线检索手册。\n")

        site = Path(temporary) / "site"
        run([*_command_prefix(), "build", str(source), "--out", str(site)])
        page_path = output.relative_to(source).with_suffix(".html")
        built_page = site / page_path
        if not built_page.is_file():
            raise RuntimeError("doc-forge build 没有发布生成的版本更新页")

        page = built_page.read_text(encoding="utf-8")
        for expected in (
            "class=\"content release-notes\"",
            "功能：新增中文全文检索",
            "修复：空关键词不再导致崩溃",
            "维护者补充：本次更新让读者可以离线检索手册。",
            "https://github.com/example/doc-forge-demo/commit/",
            "https://github.com/example/doc-forge-demo/issues/101",
            "https://github.com/example/doc-forge-demo/issues/103",
        ):
            if expected not in page:
                raise RuntimeError(f"构建后的页面缺少预期内容或链接：{expected}")

        navigation = (site / "index.html").read_text(encoding="utf-8")
        if f'href="{page_path.as_posix()}"' not in navigation:
            raise RuntimeError("生成页面没有出现在手册导航中")
        open_release_page(site, page_path)

    print("发布说明冒烟检查通过：已从真实 Git 标签生成、人工修改、构建并打开中文版本页。")


if __name__ == "__main__":
    main()
