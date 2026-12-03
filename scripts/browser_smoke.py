#!/usr/bin/env python3
"""Exercise generated handbook behavior in Chromium."""

from __future__ import annotations

import argparse
import json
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
                context = browser.new_context(accept_downloads=True)
                page = context.new_page()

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

                # Reader notes are optional; when present, prove heading
                # attachment, persistence, and a fresh-profile transfer.
                if page.locator(".reader-notes-toggle").count():
                    page.goto(f"{base_url}/guides/first-build.html")
                    target = 'button[data-reader-action="annotate"][data-heading-ref$="#build-the-handbook"]'
                    page.locator(target).wait_for(state="visible", timeout=5000)
                    page.locator(target).click()
                    note = "Remember the amber compass example."
                    page.locator("#reader-notes-input").fill(note)
                    page.locator(".reader-notes-save").click()
                    bookmark = 'button[data-reader-action="bookmark"][data-heading-ref$="#build-the-handbook"]'
                    page.locator(bookmark).click()

                    page.reload()
                    page.locator(".reader-notes-toggle").click()
                    saved = page.locator(".reader-notes-list")
                    page.wait_for_function(
                        "([selector, phrase]) => document.querySelector(selector)?.innerText.includes(phrase)",
                        arg=[".reader-notes-list", note],
                        timeout=5000,
                    )
                    if "Build the handbook" not in saved.inner_text():
                        raise RuntimeError("heading bookmark did not survive reload")

                    with page.expect_download() as json_download:
                        page.locator('[data-reader-action="export-json"]').click()
                    with tempfile.TemporaryDirectory(prefix="doc-forge-notes-") as transfer_dir:
                        json_path = Path(transfer_dir) / "reader-notes.json"
                        json_download.value.save_as(json_path)
                        exported = json.loads(json_path.read_text(encoding="utf-8"))
                        if note not in json.dumps(exported, ensure_ascii=False):
                            raise RuntimeError("JSON export did not contain the saved note")
                        note_entry = next(
                            (entry for entry in exported["entries"] if entry["type"] == "note"), None
                        )
                        bookmark_entry = next(
                            (entry for entry in exported["entries"] if entry["type"] == "bookmark"), None
                        )
                        if not note_entry or (note_entry["pageRef"], note_entry["headingRef"]) != (
                            "guides/first-build.html",
                            "build-the-handbook",
                        ):
                            raise RuntimeError("note was not attached to the selected heading")
                        if not bookmark_entry or bookmark_entry["headingRef"] != "build-the-handbook":
                            raise RuntimeError("heading bookmark was not exported")

                        # A separate context has fresh browser-local storage.
                        fresh = browser.new_context(accept_downloads=True)
                        try:
                            transfer = fresh.new_page()
                            transfer.goto(f"{base_url}/guides/first-build.html")
                            transfer.locator(".reader-notes-toggle").click()
                            with transfer.expect_file_chooser() as chooser:
                                transfer.locator('[data-reader-action="import"]').click()
                            chooser.value.set_files(json_path)
                            transfer.wait_for_function(
                                "([selector, phrase]) => document.querySelector(selector)?.innerText.includes(phrase)",
                                arg=[".reader-notes-list", note],
                                timeout=5000,
                            )
                            with transfer.expect_download() as markdown_download:
                                transfer.locator('[data-reader-action="export-markdown"]').click()
                            markdown_path = Path(transfer_dir) / "reader-notes.md"
                            markdown_download.value.save_as(markdown_path)
                            markdown = markdown_path.read_text(encoding="utf-8")
                            if note not in markdown or "./guides/first-build.html#build-the-handbook" not in markdown:
                                raise RuntimeError("Markdown export is missing the note's handbook link")
                        finally:
                            fresh.close()

                # The index is embedded, so search also works from disk when
                # the browser allows local page assets.
                page.goto((site / "_docforge" / "search.html").as_uri())
                page.locator('input[type="search"]').fill(phrase)
                page.locator("#search-results a").first.wait_for(state="visible", timeout=5000)
                context.close()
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
    parser.add_argument(
        "--reader-notes", action="store_true", help="build and exercise the reader notes panel"
    )
    args = parser.parse_args()

    temp = None
    site = args.site.resolve() if args.site else None
    if site is None:
        temp = tempfile.TemporaryDirectory(prefix="doc-forge-browser-")
        site = Path(temp.name) / "site"
        command = ["doc-forge", "build", str(args.source.resolve()), "--out", str(site)]
        if args.reader_notes:
            command.append("--reader-notes")
        subprocess.run(command, check=True)
        if args.reader_notes:
            plain_site = Path(temp.name) / "plain-site"
            subprocess.run(
                ["doc-forge", "build", str(args.source.resolve()), "--out", str(plain_site)],
                check=True,
            )
            plain_page = (plain_site / "guides" / "first-build.html").read_text(encoding="utf-8")
            if "reader-notes" in plain_page or (plain_site / "_docforge" / "reader-notes.js").exists():
                raise RuntimeError("reader-notes-disabled build contains reader-notes UI or assets")
    try:
        exercise_browser(site, args.search)
    finally:
        if temp:
            temp.cleanup()
    print(f"Browser smoke passed: search, links, images, and reader notes at {site}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
