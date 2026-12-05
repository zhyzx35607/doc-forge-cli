#!/usr/bin/env python3
"""Build and serve the localized handbook example through the installed CLI."""

from __future__ import annotations

import html.parser
import os
import subprocess
import tempfile
import threading
import urllib.parse
import urllib.request
import venv
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "localized_handbooks"


class LinkParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, dict[str, str | None]]] = []
        self._current: dict[str, str | None] | None = None
        self._text: list[str] = []
        self.nav_labels: list[str] = []
        self._language_nav = False
        self.language_nav_links: list[tuple[str, dict[str, str | None]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "nav" and attributes.get("aria-label", "").casefold() == "language":
            self._language_nav = True
        if tag == "a":
            self._current = attributes
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._current is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._current is not None:
            link = (" ".join(" ".join(self._text).split()), self._current)
            self.links.append(link)
            if self._language_nav:
                self.language_nav_links.append(link)
            self._current = None
            self._text = []
        elif tag == "nav" and self._language_nav:
            self._language_nav = False


def run(command: list[str]) -> None:
    subprocess.run(command, cwd=ROOT, check=True)


def anchor(parser: LinkParser, text: str) -> dict[str, str | None]:
    for label, attributes in parser.links:
        if label == text:
            return attributes
    raise RuntimeError(f"Expected link not found: {text}")


def fetch(base_url: str, path: str) -> tuple[str, str, LinkParser]:
    url = urllib.parse.urljoin(base_url, path)
    with urllib.request.urlopen(url, timeout=5) as response:
        body = response.read().decode("utf-8")
        final_url = response.geturl()
    parser = LinkParser()
    parser.feed(body)
    return final_url, body, parser


def serve_and_check(site: Path) -> None:
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(site), **kwargs)

        def log_message(self, _format: str, *_args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{server.server_address[1]}/"
        try:
            english_url, english_html, english = fetch(base_url, "en/index.html")
            if 'lang="en"' not in english_html:
                raise RuntimeError("English page is missing lang=\"en\"")

            # Follow an ordinary handbook link and confirm its locale is preserved.
            setup_href = anchor(english, "Make your first build").get("href")
            setup_url, setup_html, english_setup = fetch(english_url, setup_href or "")
            if not setup_url.endswith("/en/guides/first-build.html"):
                raise RuntimeError(f"English cross-page link left its locale: {setup_url}")
            if "Make your first build" not in setup_html:
                raise RuntimeError("English cross-page target did not contain the expected page")

            # Follow the equivalent-language link and verify a Unicode output path over HTTP.
            translated_href = next(
                (attrs.get("href") for label, attrs in english_setup.language_nav_links if label == "简体中文"),
                None,
            )
            if not translated_href:
                raise RuntimeError("English page has no Chinese language link")
            translated_url = urllib.parse.urljoin(setup_url, translated_href)
            if "%E6%8C%87%E5%8D%97" not in translated_url:
                raise RuntimeError(f"Chinese page URL did not percent-encode its Unicode path: {translated_url}")
            zh_url, zh_html, chinese = fetch(base_url, translated_url)
            if not zh_url.endswith("/zh/%E6%8C%87%E5%8D%97/%E9%A6%96%E6%AC%A1%E6%9E%84%E5%BB%BA.html"):
                raise RuntimeError(f"Language switch did not select the equivalent Chinese page: {zh_url}")
            if 'lang="zh-Hans"' not in zh_html or "开始首次构建" not in zh_html:
                raise RuntimeError("Chinese equivalent page has incorrect language metadata or content")

            # Follow the Chinese page's own cross-page link back to the Chinese home page.
            home_href = anchor(chinese, "手册首页").get("href")
            home_url, home_html, _ = fetch(zh_url, home_href or "")
            if not home_url.endswith("/zh/index.html") or 'lang="zh-Hans"' not in home_html:
                raise RuntimeError("Chinese internal link did not stay in the Chinese locale")

            # A missing translation advertises the original English page explicitly.
            faq_url, _, faq = fetch(base_url, "en/reference/common-questions.html")
            original_href = next(
                (attrs.get("href") for label, attrs in faq.language_nav_links if label == "View original in English"),
                None,
            )
            if not original_href:
                raise RuntimeError("Missing translation does not link explicitly to its English original")
            original_url, original_html, _ = fetch(faq_url, original_href)
            if not original_url.endswith("/en/reference/common-questions.html") or 'lang="en"' not in original_html:
                raise RuntimeError("Missing-translation link did not resolve to the default-language original")

            # The default-language entry on a translated page returns to the same stable page ID.
            default_href = next(
                (attrs.get("href") for label, attrs in chinese.language_nav_links if label == "English"),
                None,
            )
            if not default_href:
                raise RuntimeError("Chinese page has no default-language link")
            default_url, default_html, _ = fetch(base_url, urllib.parse.urljoin(zh_url, default_href))
            if not default_url.endswith("/en/guides/first-build.html") or 'lang="en"' not in default_html:
                raise RuntimeError("Default-language switch did not select the equivalent English page")
        finally:
            server.shutdown()
            thread.join(timeout=5)


def main() -> int:
    tmp_parent = Path(os.environ.get("TMPDIR", tempfile.gettempdir())).resolve()
    tmp_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="doc-forge-localized-", dir=tmp_parent) as temporary:
        work = Path(temporary)
        environment = work / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        cli = environment / ("Scripts/doc-forge.exe" if os.name == "nt" else "bin/doc-forge")
        python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        run([str(python), "-m", "pip", "install", str(ROOT)])

        site = work / "site"
        run([str(cli), "build", str(EXAMPLE), "--out", str(site)])
        serve_and_check(site)
    print("Localized handbook smoke passed through the installed CLI and local HTTP server")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
