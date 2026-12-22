#!/usr/bin/env python3
"""通过已安装的 CLI 和缓存 Chromium 验证搬迁后的三页中文离线站点。"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from smoke_assemble_handbook import cli_environment, require, run_command, snapshot
from smoke_offline_html import _find_chromium


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "offline_site"
PAGES = {
    "index.html": "离线文档交付",
    "指南/快速开始.html": "快速开始",
    "指南/交付检查.html": "交付检查",
}


def check_browser(site: Path) -> None:
    try:
        from playwright.sync_api import expect, sync_playwright
    except ImportError as error:
        raise RuntimeError("需要已有 Playwright 和缓存 Chromium；此脚本不会下载浏览器。") from error

    requests: list[str] = []
    external_requests: set[str] = set()
    errors: dict[str, list] = {
        "console.error": [], "pageerror": [], "requestfailed": [], "http_5xx": [],
    }
    with sync_playwright() as playwright:
        executable = _find_chromium(playwright) or Path(playwright.chromium.executable_path)
        browser = playwright.chromium.launch(headless=True, executable_path=str(executable))
        try:
            context = browser.new_context(offline=True)

            def route_request(route) -> None:
                if urlsplit(route.request.url).scheme.lower() not in {"file", "data"}:
                    external_requests.add(route.request.url)
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", route_request)
            context.on("request", lambda request: requests.append(request.url))
            context.on("requestfailed", lambda request: errors["requestfailed"].append(
                {"url": request.url, "failure": request.failure}
            ))
            context.on("response", lambda response: errors["http_5xx"].append(
                {"url": response.url, "status": response.status}
            ) if 500 <= response.status < 600 else None)
            page = context.new_page()
            page.set_default_timeout(10_000)
            page.on("console", lambda message: errors["console.error"].append(message.text)
                    if message.type == "error" else None)
            page.on("pageerror", lambda error: errors["pageerror"].append(str(error)))

            def follow(link, destination: str, fragment: str = "") -> None:
                href = urlsplit(link.get_attribute("href") or "")
                require(
                    not href.scheme and not href.netloc and not href.path.startswith("/"),
                    f"链接不是可搬迁的相对路径：{href.geturl()}",
                )
                link.click()
                expected = (site / destination).as_uri()
                expect(page).to_have_url(expected + ("#" + quote(fragment) if fragment else ""))
                expect(page.locator("main h1")).to_contain_text(PAGES[destination])
                if fragment:
                    expect(page.locator(f"main h2[id='{fragment}']:target")).to_be_in_viewport()

            def check_image(relative_source: str) -> None:
                image = page.locator("main img")
                expect(image).to_have_count(1)
                expect(image).to_be_visible()
                expect(image).to_have_js_property("complete", True)
                require(image.evaluate("image => image.naturalWidth") > 0, "本地 SVG 未加载")
                require(
                    unquote(image.get_attribute("src") or "") == relative_source,
                    f"本地 SVG 相对路径不正确：{image.get_attribute('src')}",
                )

            page.goto((site / "index.html").as_uri(), wait_until="load")
            require(page.evaluate("navigator.onLine") is False, "浏览器没有处于断网状态")
            expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
            for destination, title in PAGES.items():
                tree = page.get_by_role("navigation", name="文档目录")
                expect(tree.get_by_role("link")).to_have_count(3)
                follow(tree.get_by_role("link", name=title, exact=True), destination)
            follow(tree.get_by_role("link", name="离线文档交付", exact=True), "index.html")
            check_image("assets/阅读流程.svg")
            follow(
                page.get_by_role("navigation", name="页内导航").get_by_role(
                    "link", name="阅读路线", exact=True
                ),
                "index.html", "阅读路线",
            )
            follow(
                page.locator("main").get_by_role("link", name="快速开始：第一次浏览", exact=True),
                "指南/快速开始.html", "第一次浏览",
            )
            check_image("../assets/阅读流程.svg")
            follow(
                page.get_by_role("navigation", name="页内导航").get_by_role(
                    "link", name="第一次浏览", exact=True
                ),
                "指南/快速开始.html", "第一次浏览",
            )
            follow(
                page.locator("main").get_by_role("link", name="交付检查的验收清单", exact=True),
                "指南/交付检查.html", "验收清单",
            )
            follow(page.locator("main").get_by_role("link", name="返回首页", exact=True), "index.html")
            follow(
                page.locator("main").get_by_role("link", name="交付检查：验收清单", exact=True),
                "指南/交付检查.html", "验收清单",
            )
            follow(
                page.locator("main").get_by_role("link", name="快速开始的第一次浏览", exact=True),
                "指南/快速开始.html", "第一次浏览",
            )
            follow(page.locator("main").get_by_role("link", name="返回首页", exact=True), "index.html")
            page.wait_for_load_state("load")
            print("PASS 三页文件导航、页内导航、跨页中文锚点、嵌套相对链接及两处本地 SVG")
        finally:
            browser.close()
            external_requests.update(
                url for url in requests if urlsplit(url).scheme.lower() not in {"file", "data"}
            )
            local_files = {
                Path(unquote(urlsplit(url).path)).resolve()
                for url in requests if urlsplit(url).scheme.lower() == "file"
            }
            errors["external_requests"] = sorted(external_requests)
            errors["missing_or_out_of_bundle_files"] = [
                str(path) for path in sorted(local_files)
                if not path.is_relative_to(site) or not path.is_file()
            ]
            print(json.dumps({
                "browser": str(executable), "offline": True, "requests": len(requests),
                "unique_local_files": len(local_files), **errors,
            }, ensure_ascii=False, indent=2))
        require(not any(errors.values()), "断网浏览出现请求或运行错误，详见上方记录")
    print("PASS file:// 离线阅读：外部请求、requestfailed、console.error、pageerror 和 HTTP 5xx 均为零")


def main() -> int:
    require(EXAMPLE.is_dir(), f"示例目录不存在：{EXAMPLE}")
    original = snapshot(EXAMPLE)
    with tempfile.TemporaryDirectory(prefix="doc-forge-offline-site-") as temporary:
        work = Path(temporary).resolve()
        environment = cli_environment(work, clean_install=False)
        executable = shutil.which("doc-forge", path=environment["PATH"])
        require(executable is not None, "PATH 中未找到已安装的 doc-forge")
        source = work / "中文 源文档"
        output = work / "原始 站点"
        site = work / "搬迁后" / "离线 阅读站"
        shutil.copytree(EXAMPLE, source)
        run_command([executable, "site", "build", str(source), "--out", str(output)], work, environment)
        require(snapshot(source) == original, "构建修改了源 Markdown 或图片")
        generated = {path.relative_to(output).as_posix() for path in output.rglob("*.html")}
        require(generated == set(PAGES) | {"print.html"}, f"生成页面与三页示例不符：{sorted(generated)}")
        site.parent.mkdir()
        shutil.move(str(output), str(site))
        shutil.rmtree(source)
        require(not source.exists() and not output.exists(), "原始文档或原输出位置仍存在")
        print(f"PASS 站点已搬迁至 {site}，复制的源文档已删除")
        check_browser(site)
    require(snapshot(EXAMPLE) == original, "仓库中的示例文件发生了变化")
    print("PASS 已安装 doc-forge site build 的可搬迁离线站点冒烟检查")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
