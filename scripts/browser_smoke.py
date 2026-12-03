#!/usr/bin/env python3
"""Exercise search, heading links, and copied images in a real browser."""

from __future__ import annotations

import argparse
import re
import subprocess
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format: str, *_args: object) -> None:
        pass


def subdirectory_server(site: Path) -> tuple[ThreadingHTTPServer, str]:
    class Handler(QuietHandler):
        def translate_path(self, request_path: str) -> str:
            path = unquote(urlsplit(request_path).path)
            prefix = "/handbook"
            if path == prefix:
                path = "/"
            elif path.startswith(prefix + "/"):
                path = path[len(prefix) :]
            else:
                path = "/__outside_handbook__"
            return str(site / path.lstrip("/")) if path != "/" else str(site)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/handbook"


def page_with_image(site: Path) -> Path:
    for candidate in sorted(site.rglob("*.html")):
        if candidate.relative_to(site).as_posix() == "_docforge/search.html":
            continue
        if re.search(r"<img\b", candidate.read_text(encoding="utf-8"), re.IGNORECASE):
            return candidate
    raise RuntimeError(f"no handbook page with an image found under {site}")


def exercise_browser(site: Path, phrase: str) -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise RuntimeError(
            "Playwright is required. Install it in the active environment and run "
            "`playwright install chromium` (set PLAYWRIGHT_BROWSERS_PATH to a temp directory if needed)."
        ) from error

    server, base_url = subdirectory_server(site)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True, args=["--allow-file-access-from-files"]
            )
            try:
                page = browser.new_page()

                page.goto(f"{base_url}/_docforge/search.html")
                search = page.locator('input[type="search"]')
                search.fill(phrase)
                results = page.locator("#search-results a")
                results.first.wait_for(state="visible", timeout=5000)
                results.first.click()

                anchors = page.locator(".heading-anchor")
                if anchors.count() == 0:
                    raise RuntimeError("search result page has no heading links")
                anchors.first.click(force=True)
                fragment = unquote(urlsplit(page.url).fragment)
                if not fragment or page.locator(f'#{fragment}').count() == 0:
                    raise RuntimeError("following a heading link did not reach its heading")

                image_page = page_with_image(site).relative_to(site).as_posix()
                page.goto(f"{base_url}/{image_page}")
                image = page.locator("img").first
                image.wait_for(state="visible", timeout=5000)
                page.wait_for_function(
                    "image => image.complete && image.naturalWidth > 0",
                    arg=image.element_handle(),
                    timeout=5000,
                )

                # The index is embedded, so search also works from disk when
                # the browser allows local page assets.
                page.goto((site / "_docforge" / "search.html").as_uri())
                page.locator('input[type="search"]').fill(phrase)
                page.locator("#search-results a").first.wait_for(state="visible", timeout=5000)
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, help="existing generated site; build one if omitted")
    parser.add_argument("--source", type=Path, default=Path("examples/handbook"))
    parser.add_argument("--search", default="offline handbook", help="phrase to enter into local search")
    args = parser.parse_args()

    temp = None
    site = args.site.resolve() if args.site else None
    if site is None:
        temp = tempfile.TemporaryDirectory(prefix="doc-forge-browser-")
        site = Path(temp.name) / "site"
        subprocess.run(
            ["doc-forge", "build", str(args.source.resolve()), "--out", str(site)], check=True
        )
    try:
        exercise_browser(site, args.search)
    finally:
        if temp:
            temp.cleanup()
    print(f"Browser smoke passed: search, heading link, and image at {site}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
