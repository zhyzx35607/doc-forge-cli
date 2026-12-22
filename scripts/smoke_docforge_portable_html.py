#!/usr/bin/env python3
"""安装并调用正式 CLI，移除源资料后用断网浏览器验收便携 HTML。"""

from __future__ import annotations

import argparse
import base64
import os
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "portable_html"
BROWSER_CACHE = Path(
    os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or Path.home() / ".cache" / "ms-playwright"
).expanduser().resolve()
SOURCE_NAME = "便携图片示例.md"
TITLE = "离线文档图片示例"
SECTION = "打开导出页面"
BODY = (
    "本示例使用两张与 Markdown 文件相邻的本地图片，标题仅包含一级和二级。",
    "导出后，只需将 HTML 文件复制到交付位置，离线打开页面并确认两张图片均能显示。",
)
IMAGES = {
    "文档与图片素材放在同一目录": ("文档 素材目录.png", "image/png"),
    "一个 HTML 文件包含样式与两张本地图片": ("单文件 交付结构.jpg", "image/jpeg"),
}


def _run(command: list[str], directory: Path, environment: dict[str, str]) -> subprocess.CompletedProcess[str]:
    print(f"$ {shlex.join(command)}", flush=True)
    print(f"工作目录：{directory}", flush=True)
    result = subprocess.run(
        command,
        cwd=directory,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.stdout:
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n", flush=True)
    if result.stderr:
        print(result.stderr, end="" if result.stderr.endswith("\n") else "\n", file=sys.stderr, flush=True)
    print(f"命令退出码：{result.returncode}", flush=True)
    if result.returncode:
        raise RuntimeError(f"命令失败：{shlex.join(command)}")
    return result


def _installed_cli(work: Path, environment: dict[str, str], cold_start: bool) -> Path:
    if not cold_start:
        executable = shutil.which("doc-forge", path=str(Path(sys.executable).parent)) or shutil.which("doc-forge")
        if executable is None:
            raise RuntimeError("找不到已安装的 doc-forge；请先安装项目，或使用 --cold-start。")
        return Path(executable).absolute()

    virtual_environment = work / "venv"
    _run([sys.executable, "-m", "venv", str(virtual_environment)], work, environment)
    executable_directory = virtual_environment / ("Scripts" if os.name == "nt" else "bin")
    python = executable_directory / ("python.exe" if os.name == "nt" else "python")
    cli = executable_directory / ("doc-forge.exe" if os.name == "nt" else "doc-forge")
    _run(
        [str(python), "-m", "pip", "install", "--disable-pip-version-check", str(ROOT)],
        work,
        environment,
    )
    imported = _run(
        [str(python), "-c", "import doc_forge; print(doc_forge.__file__)"], work, environment
    ).stdout.strip()
    if not Path(imported).resolve().is_relative_to(virtual_environment.resolve()):
        raise AssertionError(f"冷启动没有导入临时环境中的安装包：{imported}")
    if not cli.is_file():
        raise FileNotFoundError(f"安装项目后缺少正式 CLI：{cli}")
    print(f"PASS 冷启动已安装项目：{imported}", flush=True)
    return cli


def _find_chromium(playwright) -> Path:
    expected = Path(playwright.chromium.executable_path)
    revision = next(
        (parent.name.removeprefix("chromium-") for parent in expected.parents if parent.name.startswith("chromium-")),
        "",
    )
    shell = BROWSER_CACHE / f"chromium_headless_shell-{revision}" / "chrome-headless-shell-linux64/chrome-headless-shell"
    if shell.is_file():
        return shell
    if expected.is_file() and expected.is_relative_to(BROWSER_CACHE):
        return expected
    candidates = sorted(
        candidate
        for pattern in (
            "chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell",
            "chromium-*/chrome-linux64/chrome",
            "chromium-*/chrome-linux/chrome",
        )
        for candidate in BROWSER_CACHE.glob(pattern)
        if candidate.is_file()
    )
    if not candidates:
        raise RuntimeError(f"找不到已缓存的 Chromium：{BROWSER_CACHE}；此脚本不会安装或下载浏览器。")
    return candidates[-1]


def _check_browser(output: Path, screenshot: Path, expected_images: dict[str, tuple[str, bytes]]) -> None:
    try:
        from playwright.sync_api import expect, sync_playwright
    except ImportError as error:
        raise RuntimeError("运行 smoke 的 Python 需要已安装 Playwright；此脚本不会安装或下载浏览器。") from error

    requests: list[str] = []
    blocked_requests: list[str] = []
    failed_requests: list[str] = []
    errors: list[str] = []
    with sync_playwright() as playwright:
        executable = _find_chromium(playwright)
        print(f"浏览器（复用缓存）：{executable}", flush=True)
        browser = playwright.chromium.launch(headless=True, executable_path=str(executable))
        try:
            context = browser.new_context(
                offline=True, service_workers="block", viewport={"width": 1280, "height": 900}, device_scale_factor=1
            )

            def block_network(route) -> None:
                if urlsplit(route.request.url).scheme.lower() not in {"file", "data"}:
                    blocked_requests.append(route.request.url)
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", block_network)
            context.on("request", lambda request: requests.append(request.url))
            context.on("requestfailed", lambda request: failed_requests.append(request.url))
            page = context.new_page()
            page.set_default_timeout(10_000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
            page.on("websocket", lambda socket: blocked_requests.append(socket.url))
            page.goto(output.as_uri(), wait_until="load")
            if page.evaluate("navigator.onLine") is not False:
                raise AssertionError("浏览器没有进入断网状态")
            expect(page).to_have_title(TITLE)
            expect(page.locator("main h1[id]")).to_have_text(f"{TITLE}#")
            expect(page.locator("main h2[id]")).to_have_text(f"{SECTION}#")
            for paragraph in BODY:
                expect(page.locator("main")).to_contain_text(paragraph)
            print("PASS file:// 断网打开，中文标题与正文完整", flush=True)

            images = page.locator("main img")
            expect(images).to_have_count(2)
            for alternative, (mime, expected_bytes) in expected_images.items():
                image = page.get_by_role("img", name=alternative, exact=True)
                expect(image).to_be_visible()
                source = image.get_attribute("src") or ""
                prefix = f"data:{mime};base64,"
                if not source.startswith(prefix):
                    raise AssertionError(f"图片没有嵌入为 {mime} base64 data URI：{alternative}")
                if base64.b64decode(source[len(prefix):], validate=True) != expected_bytes:
                    raise AssertionError(f"内嵌图片与源文件内容不符：{alternative}")
                image.evaluate("async element => { await element.decode(); }")
                expect(image).to_have_js_property("complete", True)
                if not image.evaluate("element => element.naturalWidth > 0 && element.naturalHeight > 0"):
                    raise AssertionError(f"浏览器未成功解码图片：{alternative}")
                print(f"PASS 源图片已移除，浏览器仍成功解码 {mime}：{alternative}", flush=True)

            navigation = page.get_by_role("navigation", name="文档目录", exact=True)
            expect(navigation).to_be_visible()
            links = navigation.get_by_role("link")
            expect(links).to_have_count(2)
            heading_ids = page.locator("main h1[id], main h2[id]").evaluate_all("elements => elements.map(element => element.id)")
            if not all(heading_ids) or len(set(heading_ids)) != 2:
                raise AssertionError(f"正文标题缺少唯一锚点：{heading_ids}")
            for index, heading_id in enumerate(heading_ids):
                link = links.nth(index)
                href = link.get_attribute("href") or ""
                if not href.startswith("#") or unquote(href[1:]) != heading_id:
                    raise AssertionError(f"目录链接没有指向对应正文标题：{href}")
                link.click()
                expect(page.locator(":target")).to_have_attribute("id", heading_id)
                expect(page.locator(":target")).to_be_visible()
            print("PASS 两级目录与正文锚点匹配，实际点击跳转成功", flush=True)

            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(screenshot), full_page=True)
            unexpected_requests = [
                url for url in requests
                if urlsplit(url).scheme not in {"file", "data"}
                or (urlsplit(url).scheme == "file" and url.split("#", 1)[0] != output.as_uri())
            ]
            if blocked_requests or unexpected_requests or failed_requests or errors:
                raise AssertionError(
                    "断网页面出现外部依赖或运行错误："
                    f"拦截请求={blocked_requests}, 非交付文件请求={unexpected_requests}, "
                    f"失败请求={failed_requests}, 页面错误={errors}"
                )
            print(f"PASS 无 HTTP(S) 或其他网络请求；{len(requests)} 个请求仅访问交付 HTML/data URI", flush=True)
        finally:
            browser.close()


def _validate_screenshot(screenshot: Path) -> tuple[int, int]:
    data = screenshot.read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise AssertionError(f"截图不是有效的 PNG：{screenshot}")
    if struct.unpack(">I", data[8:12])[0] != 13:
        raise AssertionError(f"截图 PNG 头长度无效：{screenshot}")
    width, height = struct.unpack(">II", data[16:24])
    if not width or not height:
        raise AssertionError(f"截图尺寸无效：{width}×{height}")
    return width, height


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cold-start", action="store_true", help="创建临时 venv 并安装当前项目，再运行正式 CLI")
    arguments = parser.parse_args()
    temporary_root = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).expanduser().resolve()
    evidence = temporary_root / "doc-forge-portable-html"
    recipient = evidence / "交付"
    recipient.mkdir(parents=True, exist_ok=True)
    output = recipient / "便携图片示例.html"
    screenshot = evidence / "便携图片示例.png"
    output.unlink(missing_ok=True)
    screenshot.unlink(missing_ok=True)
    print(f"验收产物目录：{evidence}", flush=True)

    with tempfile.TemporaryDirectory(prefix="doc-forge-portable-html-work-", dir=temporary_root) as temporary:
        work = Path(temporary)
        cache = work / "cache"
        cache.mkdir()
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        environment.pop("PYTHONHOME", None)
        environment.update(
            TMPDIR=str(cache), TEMP=str(cache), TMP=str(cache),
            PIP_CACHE_DIR=str(cache / "pip"), UV_CACHE_DIR=str(cache / "uv"),
            XDG_CACHE_HOME=str(cache), PYTHONPYCACHEPREFIX=str(cache / "pycache"),
            PYTHONIOENCODING="utf-8", PIP_NO_INPUT="1",
            PLAYWRIGHT_BROWSERS_PATH=str(BROWSER_CACHE),
        )
        cli = _installed_cli(work, environment, arguments.cold_start)
        source_directory = work / "源资料"
        shutil.copytree(EXAMPLE, source_directory)
        source = source_directory / SOURCE_NAME
        original_markdown = source.read_bytes()
        expected_images = {
            alternative: (mime, (source_directory / "assets" / name).read_bytes())
            for alternative, (name, mime) in IMAGES.items()
        }
        staging = work / "导出"
        staging.mkdir()
        exported = staging / output.name
        _run([str(cli), "html", str(source), "--portable", "--out", str(exported)], work, environment)
        if not exported.is_file():
            raise FileNotFoundError(f"CLI 没有生成 HTML：{exported}")
        if source.read_bytes() != original_markdown:
            raise AssertionError("导出过程修改了 Markdown 源文件")
        shutil.move(str(exported), str(output))
        shutil.rmtree(source_directory)
        shutil.rmtree(staging)
        if source_directory.exists() or exported.exists():
            raise AssertionError("源资料或原导出目录仍存在")
        print(f"PASS HTML 已移交至：{output}", flush=True)
        print(f"PASS 打开浏览器前已删除临时 Markdown、两张源图片与原导出目录：{source_directory}", flush=True)
        _check_browser(output, screenshot, expected_images)

    width, height = _validate_screenshot(screenshot)
    print(f"PASS 便携 HTML：{output}", flush=True)
    print(f"PASS 全页截图：{screenshot}（{width}×{height} 像素）", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
