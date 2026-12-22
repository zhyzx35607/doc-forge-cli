#!/usr/bin/env python3
"""通过已安装的 CLI 验证可迁移的离线 HTML 图片包。"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from functools import partial
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import shlex
import shutil
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import subprocess
from tempfile import TemporaryDirectory, mkdtemp
from threading import Thread
from typing import Iterator
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

from smoke_offline_html import _find_chromium, _validate_screenshot


FIRST_IMAGE_ALT = "第一组同名图片"
SECOND_IMAGE_ALT = "第二组同名图片"
REMOTE_IMAGE_ALT = "远程示意图"
MISSING_IMAGE_NAME = "缺失图片.svg"
CODE_BLOCK = 'print("代码块保留")\n![代码块缺图](缺失.svg)\n_images/保留 图片.svg\n'

FIRST_IMAGE = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="180" height="90">'
    b'<rect width="180" height="90" fill="#2563eb"/>'
    b'<text x="18" y="52" fill="white">first local image</text></svg>'
)
SECOND_IMAGE = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="180" height="90">'
    b'<rect width="180" height="90" fill="#15803d"/>'
    b'<text x="18" y="52" fill="white">second local image</text></svg>'
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


@contextmanager
def _workspace(output_dir: Path | None) -> Iterator[Path]:
    with TemporaryDirectory(prefix="doc-forge-offline-html-bundle-") as temporary:
        workspace = Path(temporary).resolve()
        try:
            yield workspace
        finally:
            if output_dir is not None:
                root = output_dir.expanduser().resolve()
                require(not root.is_relative_to(workspace), "证据输出目录不能位于临时工作目录内。")
                root.mkdir(parents=True, exist_ok=True)
                destination = Path(mkdtemp(prefix=f"{workspace.name}-", dir=root))
                shutil.copytree(workspace, destination, dirs_exist_ok=True)
                print(f"验证记录与全部产物已复制到：{destination}", flush=True)


class _Verification:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self.messages: list[str] = []
        self.commands: list[dict[str, object]] = []
        self.requests: list[dict[str, object]] = []
        self.browser: dict[str, object] = {}
        self.checks: dict[str, bool] = {}

    def log(self, message: str) -> None:
        print(message, flush=True)
        self.messages.append(message)

    def save(self, error: BaseException | None) -> None:
        report = {
            "success": error is None,
            "error": str(error) if error is not None else None,
            "workspace": str(self.workspace),
            "commands": self.commands,
            "http_requests": self.requests,
            "browser": self.browser,
            "checks": self.checks,
            "files": [
                {"path": str(path.relative_to(self.workspace)), "bytes": path.stat().st_size}
                for path in sorted(self.workspace.rglob("*"))
                if path.is_file()
            ],
        }
        (self.workspace / "verification.log").write_text("\n".join(self.messages) + "\n", encoding="utf-8")
        (self.workspace / "verification.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )


def _run_cli(
    executable: Path, verification: _Verification, arguments: list[str], expected_code: int,
) -> subprocess.CompletedProcess[str]:
    command = [str(executable), *arguments]
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    environment["PYTHONUTF8"] = "1"
    verification.log(f"$ {shlex.join(command)}")
    result = subprocess.run(
        command,
        cwd=verification.workspace,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    verification.commands.append({
        "command": command,
        "cwd": str(verification.workspace),
        "stdout": result.stdout,
        "stderr": result.stderr,
        "exit_code": result.returncode,
        "expected_exit_code": expected_code,
    })
    verification.log(f"stdout:\n{result.stdout or '（空）'}")
    verification.log(f"stderr:\n{result.stderr or '（空）'}")
    verification.log(f"退出码：{result.returncode}（预期：{expected_code}）")
    require(
        result.returncode == expected_code,
        f"预期 doc-forge 退出码为 {expected_code}，实际为 {result.returncode}。",
    )
    return result


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.images: list[tuple[str, str]] = []
        self.text: list[str] = []
        self.preformatted_text: list[str] = []
        self._inside_pre = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "img":
            self.images.append((attributes.get("alt") or "", attributes.get("src") or ""))
        if tag == "pre":
            self._inside_pre = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "pre":
            self._inside_pre = False

    def handle_data(self, data: str) -> None:
        self.text.append(data)
        if self._inside_pre:
            self.preformatted_text.append(data)


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format: str, *_args: object) -> None:
        pass


def _fetch(url: str, expected: bytes, verification: _Verification) -> bytes:
    record: dict[str, object] = {"url": url, "status": None, "bytes_match": False}
    verification.requests.append(record)
    try:
        with urlopen(url, timeout=5) as response:
            actual = response.read()
            record.update({
                "status": response.status,
                "expected_bytes": len(expected),
                "actual_bytes": len(actual),
                "bytes_match": actual == expected,
            })
        verification.log(f"HTTP {json.dumps(record, ensure_ascii=False)}")
        require(record["status"] == 200, f"HTTP 状态错误：{url}")
        require(actual == expected, f"HTTP 响应字节与预期不符：{url}")
        return actual
    except OSError as error:
        record["error"] = str(error)
        verification.log(f"HTTP {json.dumps(record, ensure_ascii=False)}")
        raise


def _serve_and_check_copy(
    copied_bundle: Path, expected_images: dict[str, bytes], verification: _Verification,
) -> None:

    handler = partial(_QuietHandler, directory=str(copied_bundle))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{server.server_address[1]}/"
        page_bytes = _fetch(
            urljoin(base_url, "index.html"), (copied_bundle / "index.html").read_bytes(), verification,
        )
        parser = _PageParser()
        parser.feed(page_bytes.decode("utf-8"))
        parser.close()

        image_sources = dict(parser.images)
        require(
            len(parser.images) == len(expected_images) and set(image_sources) == set(expected_images),
            f"迁移页面图片 alt 不符：{sorted(image_sources)}。",
        )
        require("_images/" in image_sources[FIRST_IMAGE_ALT], "第一张本地图片不在 _images/ 下。")
        require("_images/" in image_sources[SECOND_IMAGE_ALT], "第二张本地图片不在 _images/ 下。")
        require(
            image_sources[FIRST_IMAGE_ALT] != image_sources[SECOND_IMAGE_ALT],
            "两个不同来源的同名图片被写入为同一引用。",
        )

        for alt, source in image_sources.items():
            parsed_source = urlsplit(source)
            require(
                not parsed_source.scheme and not parsed_source.netloc and not source.startswith("/"),
                f"图片引用不是相对路径：{source}",
            )
            require(
                parsed_source.path.startswith("_images/") and ".." not in Path(parsed_source.path).parts,
                f"图片引用未安全地指向 _images/：{source}",
            )
            _fetch(urljoin(base_url, source), expected_images[alt], verification)

        visible_text = "".join(parser.text)
        require(
            visible_text.count("（外部图片，需联网查看）") == 1,
            "远程图片没有恰好显示一次联网提示。",
        )
        require(
            all(not urlsplit(source).scheme.startswith("http") for _, source in parser.images),
            "远程图片被渲染成了 HTTP(S) img src。",
        )
        require(
            REMOTE_IMAGE_ALT in visible_text,
            "远程图片 alt 文本未保留为可见提示。",
        )
        require(
            "".join(parser.preformatted_text) == CODE_BLOCK,
            "代码块中的图片语法或 _images/ 字面内容被改动。",
        )
        verification.checks.update({
            "http_page_and_image_bytes": True,
            "distinct_relative_image_paths": True,
            "code_block_unchanged": True,
            "remote_image_visible_placeholder": True,
        })
        verification.log("通过：迁移副本 HTTP 页面与图片字节正确，代码块原样保留，远程图片只显示联网提示。")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _browse_offline_copy(copied_bundle: Path, verification: _Verification) -> None:
    requests: list[str] = []
    blocked: list[str] = []
    failed: list[str] = []
    errors: list[str] = []
    screenshot = verification.workspace / "迁移离线阅读.png"
    with sync_playwright() as playwright:
        executable = _find_chromium(playwright) or Path(playwright.chromium.executable_path)
        browser = playwright.chromium.launch(headless=True, executable_path=str(executable))
        verification.browser = {
            "version": browser.version,
            "executable": str(executable),
            "requests": requests,
            "blocked_requests": blocked,
            "failed_requests": failed,
            "errors": errors,
        }
        try:
            context = browser.new_context(
                offline=True, service_workers="block", viewport={"width": 1280, "height": 900},
            )

            def block_network(route) -> None:
                if urlsplit(route.request.url).scheme not in {"file", "data"}:
                    blocked.append(route.request.url)
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", block_network)
            context.on("request", lambda request: requests.append(request.url))
            context.on("requestfailed", lambda request: failed.append(request.url))
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
            page.on("websocket", lambda socket: blocked.append(socket.url))
            page.goto((copied_bundle / "index.html").as_uri(), wait_until="load")
            require(page.evaluate("navigator.onLine") is False, "迁移浏览器未处于断网状态。")
            expect(page).to_have_title("离线文档包验收")
            expect(page.locator("main")).to_contain_text("嵌套中文目录中的正文。")
            expect(page.locator("main img")).to_have_count(2)
            for alternative in (FIRST_IMAGE_ALT, SECOND_IMAGE_ALT):
                image = page.get_by_role("img", name=alternative, exact=True)
                expect(image).to_be_visible()
                image.evaluate("async element => { await element.decode(); }")
                expect(image).to_have_js_property("complete", True)
                require(
                    image.evaluate("element => element.naturalWidth > 0 && element.naturalHeight > 0"),
                    f"断网迁移副本未成功解码图片：{alternative}",
                )
            navigation = page.get_by_role("navigation", name="文档目录", exact=True)
            expect(navigation).to_be_visible()
            links = navigation.get_by_role("link")
            expect(links).to_have_count(2)
            heading_ids = page.locator("main h1[id], main h2[id]").evaluate_all(
                "elements => elements.map(element => element.id)",
            )
            require(len(set(heading_ids)) == 2 and all(heading_ids), "两级正文标题缺少唯一锚点。")
            for index, heading_id in enumerate(heading_ids):
                link = links.nth(index)
                href = link.get_attribute("href") or ""
                require(href.startswith("#") and unquote(href[1:]) == heading_id, "目录锚点不匹配。")
                link.click()
                expect(page.locator(":target")).to_have_attribute("id", heading_id)
                expect(page.locator(":target")).to_be_visible()
            expect(page.locator("main")).to_contain_text(f"{REMOTE_IMAGE_ALT}（外部图片，需联网查看）")
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(screenshot), full_page=True)
            width, height = _validate_screenshot(screenshot)
            allowed = {path.as_uri() for path in copied_bundle.rglob("*") if path.is_file()}
            require(
                all(url.split("#", 1)[0] in allowed for url in requests),
                f"浏览器请求了迁移包外的资源：{requests}",
            )
            require(not blocked and not failed and not errors, f"断网浏览失败：{blocked}; {failed}; {errors}")
            verification.browser.update({
                "offline": True, "decoded_images": 2, "clicked_heading_ids": heading_ids,
                "screenshot": screenshot.name, "screenshot_size": [width, height],
            })
            verification.checks.update({
                "offline_browser_images_decoded_after_migration": True,
                "chinese_and_space_paths_in_browser": True,
                "two_level_toc_clicks": True,
                "offline_browser_remote_placeholder_and_no_external_requests": True,
            })
            verification.log(
                f"通过：Chromium {browser.version} 断网打开迁移副本；中文与空格路径图片解码成功；"
                f"两级目录点击成功；远程图片中文提示可见且无外部请求；截图 {width}×{height}。"
            )
        finally:
            browser.close()


def _run_smoke(executable: Path, verification: _Verification) -> None:
    workspace = verification.workspace
    source_root = workspace / "源 fixture"
    source = source_root / "章节" / "嵌套" / "离线打包.md"
    first_image = source.parent / "第一组" / "同名 图片.svg"
    second_image = source.parent / "第二组" / "同名 图片.svg"
    bundle = workspace / "导出包"
    copied_bundle = workspace / "迁移副本" / "离线 文档包"
    missing_source = source.parent / "缺图.md"
    missing_output = workspace / "缺图失败输出"

    first_image.parent.mkdir(parents=True, exist_ok=True)
    second_image.parent.mkdir(parents=True, exist_ok=True)
    first_image.write_bytes(FIRST_IMAGE)
    second_image.write_bytes(SECOND_IMAGE)
    source.write_text(
        "# 离线文档包验收\n\n"
        "嵌套中文目录中的正文。\n\n"
        "## 中文图片与目录\n\n"
        f"![{FIRST_IMAGE_ALT}](<第一组/同名 图片.svg>)\n\n"
        f"![{SECOND_IMAGE_ALT}](<第二组/同名 图片.svg>)\n\n"
        f"![{REMOTE_IMAGE_ALT}](https://example.invalid/远程.svg)\n\n"
        f"```python\n{CODE_BLOCK}```\n",
        encoding="utf-8",
    )
    require(first_image.name == second_image.name, "fixture 图片必须同名。")
    require(first_image.read_bytes() != second_image.read_bytes(), "fixture 同名图片必须有不同字节。")

    missing_source.write_text(
        f"# 缺图诊断\n缺图段落正文。\n![缺失图片]({MISSING_IMAGE_NAME})\n",
        encoding="utf-8",
    )
    source_snapshot = {
        path.relative_to(source_root): path.read_bytes()
        for path in source_root.rglob("*")
        if path.is_file()
    }

    result = _run_cli(
        executable,
        verification,
        ["html", str(source), "--bundle", "--out", str(bundle)],
        expected_code=0,
    )
    require((bundle / "index.html").is_file(), "导出包缺少 index.html。")
    require((bundle / "_images").is_dir(), "导出包缺少 _images/ 目录。")
    require(str(bundle / "index.html") in result.stdout, "CLI stdout 未报告生成的入口页面。")
    image_files = sorted(path for path in (bundle / "_images").iterdir() if path.is_file())
    require(len(image_files) == 2, f"导出包应包含 2 张本地图片，实际为 {len(image_files)} 张。")

    missing_result = _run_cli(
        executable,
        verification,
        ["html", str(missing_source), "--bundle", "--out", str(missing_output)],
        expected_code=2,
    )
    require(f"{missing_source}:3:" in missing_result.stderr, "缺图诊断未包含源文件路径或第 3 行。")
    require(MISSING_IMAGE_NAME in missing_result.stderr, "缺图诊断未包含原始图片引用。")
    require("图片文件不存在" in missing_result.stderr, "缺图诊断未包含图片缺失原因。")
    require(not missing_output.exists(), "缺图失败时仍生成了不完整文档包。")
    verification.checks["missing_image_source_line_reference_and_no_partial_output"] = True

    copied_bundle.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(bundle, copied_bundle)
    require(
        not (bundle / "index.html").samefile(copied_bundle / "index.html"),
        "迁移副本的入口页面仍与原包共享同一文件。",
    )
    isolated = workspace / "隔离原始路径"
    isolated.mkdir()
    source_root.rename(isolated / source_root.name)
    try:
        bundle.rename(isolated / bundle.name)
        try:
            require(not source_root.exists() and not bundle.exists(), "HTTP 验证前原路径仍存在。")
            verification.checks["original_paths_unavailable_during_http"] = True
            verification.log(f"HTTP 验证期间源目录和原文档包均已搬离：{source_root}；{bundle}")
            expected_images = {FIRST_IMAGE_ALT: FIRST_IMAGE, SECOND_IMAGE_ALT: SECOND_IMAGE}
            _serve_and_check_copy(copied_bundle, expected_images, verification)
            _browse_offline_copy(copied_bundle, verification)
        finally:
            (isolated / bundle.name).rename(bundle)
    finally:
        (isolated / source_root.name).rename(source_root)
        isolated.rmdir()

    current_snapshot = {
        path.relative_to(source_root): path.read_bytes()
        for path in source_root.rglob("*")
        if path.is_file()
    }
    for relative_path, original in sorted(source_snapshot.items()):
        verification.log(
            f"源文件核对：{relative_path}；{len(original)} 字节；"
            f"字节保持不变：{current_snapshot.get(relative_path) == original}"
        )
    require(current_snapshot == source_snapshot, "导出过程修改了源 Markdown 或图片 fixture。")
    verification.checks["all_source_paths_and_bytes_unchanged"] = True
    verification.log("通过：缺图诊断包含源文件、第 3 行及原始图片引用，无不完整包，所有源文件字节保持不变。")
    verification.log(f"源 fixture：{source_root}\n导出文档包：{bundle}\n迁移副本：{copied_bundle}")
    verification.log("产物清单：")
    for path in sorted(item for item in workspace.rglob("*") if item.is_file()):
        verification.log(f"- {path.relative_to(workspace)} ({path.stat().st_size} 字节)")


def main() -> int:
    parser = argparse.ArgumentParser(description="使用 PATH 中已安装的 doc-forge 验证离线 HTML 图片包。")
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="将临时目录内的 fixture、产物及完整验证日志复制到此目录；默认完成后全部清理。",
    )
    args = parser.parse_args()

    found = shutil.which("doc-forge")
    require(found is not None, "PATH 中未找到已安装的 doc-forge 命令；请先安装项目。")
    executable = Path(found).resolve()
    with _workspace(args.output_dir) as workspace:
        verification = _Verification(workspace)
        verification.log(f"烟测工作目录：{workspace}\n已安装的 CLI：{executable}")
        error = None
        try:
            _run_smoke(executable, verification)
        except BaseException as caught:
            error = caught
            verification.log(f"离线 HTML 文档包烟测失败：{caught}")
            raise
        finally:
            verification.save(error)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, UnicodeError, ValueError) as error:
        raise SystemExit(f"离线 HTML 文档包烟测失败：{error}") from error
