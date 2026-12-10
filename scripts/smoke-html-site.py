#!/usr/bin/env python3
"""Verify a CLI-exported handbook in offline Chromium using file:// URLs."""

from __future__ import annotations

import argparse
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", required=True, type=Path, help="html-site CLI output directory")
    parser.add_argument("--screenshots", type=Path, help="optional directory for evidence screenshots")
    args = parser.parse_args()
    site = args.site.resolve()
    if not (site / "index.html").is_file():
        parser.error(f"site entry page not found: {site / 'index.html'}")
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)

    requests: list[str] = []
    failures: list[str] = []
    page_errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        browser_version = browser.version
        context = browser.new_context(offline=True)
        page = context.new_page()
        page.set_default_timeout(5_000)
        page.on("request", lambda request: requests.append(request.url))
        page.on("requestfailed", lambda request: failures.append(f"{request.url}: {request.failure}"))
        page.on("pageerror", lambda error: page_errors.append(str(error)))

        page.goto((site / "index.html").as_uri())
        toc_link = page.locator('aside nav a[href="guides/publishing.html"]')
        toc_link.click()
        expect(page).to_have_url((site / "guides/publishing.html").as_uri())
        expect(page.locator("main h1")).to_contain_text("Publish and share the handbook")
        expect(page.locator('aside nav a[aria-current="page"]')).to_have_text("Publish and share the handbook")
        image = page.locator('main img[src="../assets/offline-map.svg"]')
        expect(image).to_be_visible()
        expect(image).to_have_js_property("complete", True)
        assert image.evaluate("image => image.naturalWidth") > 0, "local SVG did not load"
        print("PASS sidebar navigation and local SVG")
        if args.screenshots:
            page.screenshot(path=args.screenshots / "publishing.png", full_page=True)

        page.goto((site / "reference/markdown.html").as_uri())
        code = page.locator("main pre.codehilite code").first
        expect(code).to_be_visible()
        expect(code).to_contain_text('handbook = Path("examples/handbook")')
        keyword = code.get_by_text("from", exact=True)
        assert keyword.evaluate("token => getComputedStyle(token).color !== getComputedStyle(token.closest('code')).color"), (
            "Python keyword lacks visible syntax coloring"
        )
        print("PASS visible code and Python syntax highlighting")
        if args.screenshots:
            page.screenshot(path=args.screenshots / "markdown.png", full_page=True)

        relative_link = page.get_by_role("link", name="the first-build guide")
        relative_link.click()
        first_build = (site / "guides/first-build.html").as_uri()
        expect(page).to_have_url(first_build)
        expect(page.locator("main h1")).to_contain_text("Make your first build")
        print("PASS cross-document link")

        page.get_by_role("link", name="organize pages").click()
        expect(page).to_have_url(first_build + "#organize-pages")
        expect(page.locator("main h2#organize-pages:target")).to_contain_text("Organize pages")
        print("PASS in-page anchor")

        context.close()
        browser.close()

    external = [url for url in requests if urlsplit(url).scheme != "file"]
    print(f"Browser: Chromium {browser_version}; requests={len(requests) - len(external)} file://, {len(external)} network")
    print(f"requestfailed={len(failures)}; pageerror={len(page_errors)}")
    if external or failures or page_errors:
        raise AssertionError(f"browser errors: network={external}, requestfailed={failures}, pageerror={page_errors}")
    print("PASS offline browser: zero network requests, request failures, and page errors")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
