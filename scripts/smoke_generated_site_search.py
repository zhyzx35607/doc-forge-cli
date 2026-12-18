#!/usr/bin/env python3
"""Exercise generated-site search in Chromium under a URL subdirectory."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from shlex import join
from urllib.parse import unquote, urljoin, urlsplit


ROOT = Path(__file__).resolve().parents[1]
MOUNT_PATH = "/handbook"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format: str, *_args: object) -> None:
        pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def build_site(work: Path) -> Path:
    source = work / "搜索验证源"
    output = work / "生成站点"
    documents = {
        "index.md": "# 搜索验证首页\n\n这是用于验证首页资源的内容。\n",
        "guides/title-match.md": (
            "# 极光导航手册\n\n"
            "这篇文档用于验证搜索能命中文档标题，正文还带有跨字段关键词校准。\n"
        ),
        "guides/body-match.md": (
            "# 设备维护指南\n\n"
            "## 校准记录\n\n"
            f"{'校准前置记录' * 90} cobalt kestrel telemetry {'校准后续记录' * 90}。\n"
        ),
        "guides/chinese-match.md": (
            "# 中文关键词验证\n\n"
            "## 图像资源检查\n\n"
            "这段正文包含青色山脊云图，专门验证中文关键词搜索，并加载站点资源图。\n\n"
            "![本地资源检查图](../assets/site-resource.svg)\n"
        ),
    }
    for relative, content in documents.items():
        path = source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    asset = source / "assets" / "site-resource.svg"
    asset.parent.mkdir(parents=True, exist_ok=True)
    asset.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="96" height="48" viewBox="0 0 96 48">'
        '<rect width="96" height="48" fill="#315b83"/><title>站点资源检查</title></svg>\n',
        encoding="utf-8",
    )

    command = [
        "uv", "run", "doc-forge", "site-export", str(source), "--out", str(output),
    ]
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    require(
        result.returncode == 0,
        f"site-export 失败，退出码 {result.returncode}\n{result.stdout}{result.stderr}",
    )
    for page in (
        "index.html",
        "guides/title-match.html",
        "guides/body-match.html",
        "guides/chinese-match.html",
    ):
        require((output / page).is_file(), f"CLI 未生成页面：{page}")
    require((output / "_docforge" / "search-index.js").is_file(), "CLI 未生成搜索索引资源")
    require((output / "_docforge" / "search.js").is_file(), "CLI 未生成搜索程序资源")
    build_record = (
        f"生成命令：{join(command)}\n"
        f"退出码：{result.returncode}\n"
        f"标准输出：\n{result.stdout}"
        f"标准错误：\n{result.stderr}"
    )
    (work / "verification.log").write_text(build_record, encoding="utf-8")
    print(build_record, end="")
    return output


def start_subdirectory_server(site: Path) -> tuple[ThreadingHTTPServer, threading.Thread, str]:
    site_root = site.resolve()

    class MountedHandler(QuietHandler):
        def translate_path(self, request_path: str) -> str:
            request = unquote(urlsplit(request_path).path)
            if request == MOUNT_PATH:
                relative = ""
            elif request.startswith(MOUNT_PATH + "/"):
                relative = request[len(MOUNT_PATH) + 1 :]
            else:
                return str(site_root / "__outside_handbook__")
            target = (site_root / relative).resolve()
            try:
                target.relative_to(site_root)
            except ValueError:
                return str(site_root / "__outside_handbook__")
            return str(target)

    server = ThreadingHTTPServer(("127.0.0.1", 0), MountedHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, f"http://127.0.0.1:{server.server_address[1]}{MOUNT_PATH}"


def require_successful_resource(
    responses: list[tuple[str, int]], mounted_path: str, description: str
) -> None:
    matches = [
        status
        for url, status in responses
        if urlsplit(url).path == mounted_path
    ]
    require(
        bool(matches) and all(status == 200 for status in matches),
        f"{description} 未从子目录正确加载：{mounted_path}（响应：{matches or '无请求'}）",
    )


def exercise_browser(site: Path, artifacts: Path) -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise RuntimeError(
            "需要 Playwright Python 包；请安装项目 test extra。"
        ) from error

    server, thread, base_url = start_subdirectory_server(site)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                responses: list[tuple[str, int]] = []
                browser_errors: list[str] = []
                page.on("response", lambda response: responses.append((response.url, response.status)))
                page.on(
                    "console",
                    lambda message: browser_errors.append(f"console.error: {message.text}")
                    if message.type == "error" else None,
                )
                page.on("pageerror", lambda error: browser_errors.append(f"pageerror: {error}"))

                nested_page = f"{base_url}/guides/chinese-match.html"
                initial_response = page.goto(nested_page, wait_until="networkidle")
                require(
                    initial_response is not None and initial_response.status == 200,
                    f"嵌套页面访问状态异常：{initial_response.status if initial_response else '无响应'}",
                )
                require(
                    page.locator("body").get_attribute("data-site-root") in {"..", "../"},
                    "嵌套页面的站点资源前缀不是相对上级目录",
                )
                for resource in (
                    "search-index.js",
                    "search.js",
                ):
                    require_successful_resource(
                        responses,
                        f"{MOUNT_PATH}/_docforge/{resource}",
                        resource,
                    )
                require_successful_resource(
                    responses, f"{MOUNT_PATH}/_docforge/site.css", "站点样式表"
                )

                image = page.locator(".content img").first
                image.wait_for(state="attached", timeout=5000)
                page.wait_for_function(
                    "image => image.complete && image.naturalWidth > 0",
                    arg=image.element_handle(),
                    timeout=5000,
                )
                require_successful_resource(
                    responses,
                    f"{MOUNT_PATH}/assets/site-resource.svg",
                    "Markdown 图片资源",
                )
                print("通过 子目录中的 CSS、搜索脚本、索引和 Markdown 图片加载")

                search = page.locator("#site-search")
                results = page.locator("#search-results a.search-result")

                search.fill("极光导航手册")
                title_result = page.locator("#search-results a.search-result").filter(
                    has_text="极光导航手册"
                )
                title_result.wait_for(state="visible", timeout=5000)
                require(
                    "这篇文档用于验证搜索能命中文档标题，正文还带有跨字段关键词校准。"
                    in title_result.locator("xpath=..").locator(".search-snippet").inner_text(),
                    "标题命中结果没有展示页面正文摘要",
                )
                title_result_urls = [
                    urljoin(page.url, href)
                    for href in page.locator("#search-results a.search-result").evaluate_all(
                        "anchors => anchors.map(anchor => anchor.getAttribute('href'))"
                    )
                ]
                require(
                    any(
                        urlsplit(url).path == f"{MOUNT_PATH}/guides/title-match.html"
                        for url in title_result_urls
                    ),
                    "标题关键词没有返回对应文档",
                )
                print("通过 标题搜索")

                search.fill("极光 校准")
                cross_field_result = results.filter(has_text="极光导航手册")
                cross_field_result.wait_for(state="visible", timeout=5000)
                require(
                    "跨字段关键词校准"
                    in cross_field_result.locator("xpath=..")
                    .locator(".search-snippet")
                    .inner_text(),
                    "标题与正文分布的多词查询没有展示命中摘要",
                )
                print("通过 标题与正文分布的多词搜索")

                search.fill("青色山脊云图")
                chinese_result = results.filter(has_text="中文关键词验证")
                chinese_result.wait_for(state="visible", timeout=5000)
                require(
                    "青色山脊云图"
                    in chinese_result.locator("xpath=..").locator(".search-snippet").inner_text(),
                    "中文正文搜索结果没有展示命中摘要",
                )
                chinese_urls = [
                    urljoin(page.url, href)
                    for href in page.locator("#search-results a.search-result").evaluate_all(
                        "anchors => anchors.map(anchor => anchor.getAttribute('href'))"
                    )
                ]
                require(
                    any(
                        urlsplit(url).path == f"{MOUNT_PATH}/guides/chinese-match.html"
                        for url in chinese_urls
                    ),
                    "中文关键词没有返回对应文档",
                )
                page.screenshot(path=str(artifacts / "中文正文搜索.png"), full_page=True)
                print("通过 中文正文搜索与命中摘要")

                search.fill("no-such-docforge-result-84721")
                require(
                    page.locator("#search-status").inner_text() == "没有找到匹配内容",
                    "无结果搜索没有显示明确的空结果状态",
                )
                require(results.count() == 0, "无结果搜索仍显示结果条目")
                print("通过 无结果搜索")

                search.fill("cobalt kestrel telemetry")
                results.first.wait_for(state="visible", timeout=5000)
                require(
                    "cobalt kestrel telemetry" in results.first.locator("xpath=..")
                    .locator(".search-snippet").inner_text(),
                    "正文搜索结果没有展示命中摘要",
                )
                require(
                    len(results.first.locator("xpath=..").locator(".search-snippet").inner_text()) <= 142,
                    "正文搜索摘要没有限制为精简片段",
                )
                result_url = urljoin(page.url, results.first.get_attribute("href") or "")
                result_parts = urlsplit(result_url)
                require(
                    result_parts.path == f"{MOUNT_PATH}/guides/body-match.html",
                    f"正文搜索结果链接不在挂载子目录或指向错误页面：{result_url}",
                )
                require(bool(result_parts.fragment), "搜索结果没有指向文档段落")
                results.first.click()
                page.wait_for_load_state("domcontentloaded", timeout=5000)
                require(
                    urlsplit(page.url).path == result_parts.path,
                    f"点击搜索结果后没有打开目标页面：{page.url}",
                )
                fragment = unquote(urlsplit(page.url).fragment)
                require(bool(fragment), "点击搜索结果后丢失段落锚点")
                target_text = page.evaluate(
                    "fragment => document.getElementById(fragment)?.textContent || ''",
                    fragment,
                )
                require("校准记录" in target_text, "点击搜索结果没有定位到匹配段落")
                require(
                    "cobalt kestrel telemetry" in page.locator(".content").inner_text(),
                    "跳转目标页未显示正文命中内容",
                )
                target_response = next(
                    (status for url, status in reversed(responses) if urlsplit(url).path == result_parts.path),
                    None,
                )
                require(target_response == 200, f"目标页面访问状态异常：{target_response}")
                require(
                    not any(status >= 500 for _, status in responses),
                    "浏览器请求出现 HTTP 5xx",
                )
                require(not browser_errors, "浏览器控制台或页面出现错误：" + "; ".join(browser_errors))
                page.screenshot(path=str(artifacts / "浏览器目标页.png"), full_page=True)
                access_record = (
                    "检索验证：中文标题、中文正文、命中摘要及无匹配提示均通过\n"
                    "子目录资源：CSS、搜索脚本、索引和 Markdown 图片均为 HTTP 200\n"
                    f"初始页面：{nested_page}（HTTP 200）\n"
                    f"搜索结果目标页：{result_parts.path}（HTTP {target_response}）\n"
                    f"目标锚点：#{fragment}\n"
                    "目标正文：cobalt kestrel telemetry\n"
                    f"请求记录：{responses}\n"
                    f"浏览器错误：{browser_errors}\n"
                )
                (artifacts / "目标页面访问记录.log").write_text(access_record, encoding="utf-8")
                with (artifacts / "verification.log").open("a", encoding="utf-8") as record:
                    record.write("\n浏览器验证记录：\n" + access_record)
                print("通过 正文搜索、子目录结果链接和段落跳转")
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def main() -> int:
    temporary_root = Path(tempfile.gettempdir())
    artifacts = Path(tempfile.mkdtemp(prefix="doc-forge-site-search-", dir=temporary_root))
    site = build_site(artifacts)
    exercise_browser(site, artifacts)
    print(f"站点搜索浏览器冒烟通过；验证记录与截图保存在：{artifacts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
