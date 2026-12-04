#!/usr/bin/env python3
"""Exercise the installed CLI from OpenAPI input through a built endpoint page."""

from __future__ import annotations

import html.parser
import http.server
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import urllib.request
from functools import partial
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "examples" / "api-reference" / "openapi.yaml"
BASE_URL = "https://api.example.test/v1"


class PageLinks(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.ids: set[str] = set()
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a" and attributes.get("href"):
            self.links.append(attributes["href"] or "")
        if attributes.get("id"):
            self.ids.add(attributes["id"] or "")

    def handle_data(self, data: str) -> None:
        self.text.append(data)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


def run_cli(cli: str, *args: str) -> None:
    result = subprocess.run(
        [cli, *args],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(
            f"{' '.join((cli, *args))} failed with {result.returncode}:\n"
            f"{result.stdout}{result.stderr}"
        )
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)


def page_links(path: Path) -> PageLinks:
    parsed = PageLinks()
    parsed.feed(path.read_text(encoding="utf-8"))
    return parsed


def parse_html(value: str) -> PageLinks:
    parsed = PageLinks()
    parsed.feed(value)
    return parsed


def main() -> int:
    cli = shutil.which("doc-forge")
    if cli is None:
        raise RuntimeError(
            "doc-forge is not installed on PATH; install the project first, "
            "then run this smoke script in that environment"
        )
    if not SPEC.is_file():
        raise RuntimeError(f"OpenAPI example is missing: {SPEC}")

    with tempfile.TemporaryDirectory(
        prefix=".doc-forge-api-smoke-", dir=ROOT
    ) as temporary:
        work = Path(temporary)
        handbook = work / "handbook"
        shutil.copytree(ROOT / "examples" / "handbook", handbook)
        output = work / "built-handbook"

        run_cli(
            cli,
            "api-reference",
            str(SPEC),
            "--handbook",
            str(handbook),
            "--base-url",
            BASE_URL,
        )
        run_cli(cli, "build", str(handbook), "--out", str(output))

        home = output / "index.html"
        if not home.is_file():
            raise RuntimeError("handbook build did not produce index.html")
        home_links = page_links(home)
        home_targets = {
            unquote(urlsplit(link).path).lstrip("./") for link in home_links.links
        }
        group_target = "api-reference/tags/notes/index.html"
        endpoint_targets = {
            target
            for target in home_targets
            if target.startswith("api-reference/tags/notes/") and target != group_target
        }
        if group_target not in home_targets or not endpoint_targets:
            raise RuntimeError(
                "handbook navigation does not link to the Notes endpoint group and pages"
            )
        for target in {group_target, *endpoint_targets}:
            if target and not (home.parent / target).is_file():
                raise RuntimeError(f"API navigation link has no built page: {target}")

        endpoint_pages = sorted(
            path
            for path in (output / "api-reference").rglob("*.html")
            if path.name != "index.html"
        )
        if not endpoint_pages:
            raise RuntimeError("build did not produce an API endpoint page")
        endpoint = next(
            (
                path
                for path in endpoint_pages
                if "curl" in " ".join(page_links(path).text).lower()
            ),
            None,
        )
        if endpoint is None:
            raise RuntimeError("no built endpoint page contains a curl example")

        handler = partial(QuietHandler, directory=str(output))
        with socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler) as server:
            server.daemon_threads = True
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            relative_endpoint = endpoint.relative_to(output).as_posix()
            endpoint_url = (
                f"http://127.0.0.1:{server.server_address[1]}/{relative_endpoint}"
            )
            try:
                with urllib.request.urlopen(endpoint_url) as response:
                    if response.status != 200:
                        raise RuntimeError(
                            f"could not open endpoint page: HTTP {response.status}"
                        )
                    endpoint_html = response.read().decode("utf-8")
            finally:
                server.shutdown()
                thread.join()
        endpoint_document = parse_html(endpoint_html)
        visible_endpoint_text = " ".join(endpoint_document.text).lower()
        if BASE_URL not in visible_endpoint_text or "curl" not in visible_endpoint_text:
            raise RuntimeError(
                "endpoint page is missing the selected base URL or curl text"
            )
        if "/notes" not in visible_endpoint_text:
            raise RuntimeError("endpoint page is missing the Notes API path")

        endpoint_links = page_links(endpoint)
        schema_links = [
            link for link in endpoint_links.links if "schema" in link.lower()
        ]
        if not schema_links:
            raise RuntimeError("endpoint page does not link to a documented schema")
        for link in schema_links:
            parts = urlsplit(link)
            target = (endpoint.parent / unquote(parts.path)).resolve()
            if parts.path and not target.is_file():
                raise RuntimeError(f"schema link has no built page: {link}")
            if parts.fragment:
                target_page = target if parts.path else endpoint
                if parts.fragment not in page_links(target_page).ids:
                    raise RuntimeError(f"schema link has no target anchor: {link}")

        print(f"Opened endpoint page: {endpoint_url}")
        print("Verified API navigation, schema links, and the selected curl example.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError) as error:
        print(f"API reference smoke failed: {error}", file=sys.stderr)
        raise SystemExit(1)
