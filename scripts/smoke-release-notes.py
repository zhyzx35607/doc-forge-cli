#!/usr/bin/env python3
"""Exercise release-note generation and publication with a real Git repository."""

from __future__ import annotations

import subprocess
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
SCRATCH = ROOT / ".tmp"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format: str, *_args: object) -> None:
        pass


def run(command: list[str], *, cwd: Path | None = None) -> str:
    result = subprocess.run(command, cwd=cwd, text=True, capture_output=True, check=False)
    if result.returncode:
        raise RuntimeError(f"Command failed: {' '.join(command)}\n{result.stderr}")
    return result.stdout


def git(repository: Path, *arguments: str) -> str:
    return run(["git", "-C", str(repository), *arguments])


def commit(repository: Path, message: str, filename: str) -> None:
    (repository / filename).write_text(f"{message}\n", encoding="utf-8")
    git(repository, "add", filename)
    git(repository, "commit", "-m", message)


def open_release_page(site: Path, page_path: Path) -> None:
    handler = partial(QuietHandler, directory=str(site))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/{quote(page_path.as_posix(), safe='/@:+-._~')}"
        with urlopen(url) as response:
            page = response.read().decode("utf-8")
            if response.status != 200 or "<h1" not in page:
                raise RuntimeError(f"Could not open published release page: {url}")
            if "Our launch team welcomes this release." not in page:
                raise RuntimeError("The maintainer edit is missing from the published release page")
    finally:
        server.shutdown()
        server.server_close()


def main() -> None:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="release-notes-smoke-", dir=SCRATCH) as temporary:
        repository = Path(temporary) / "repository"
        source = repository / "handbook"
        source.mkdir(parents=True)
        git(repository, "init", "-b", "main")
        git(repository, "config", "user.name", "Release Notes Smoke")
        git(repository, "config", "user.email", "release-notes-smoke")
        (source / "index.md").write_text("# Demo Handbook\n\nWelcome.\n", encoding="utf-8")
        git(repository, "add", "handbook/index.md")
        git(repository, "commit", "-m", "docs: Start handbook")
        git(repository, "tag", "v1.0.0")

        commit(repository, "feat: Add fast handbook search", "handbook/search.md")
        commit(repository, "fix: Handle an empty search", "handbook/empty-search.md")
        commit(repository, "feat!: Replace the search index format", "handbook/index-format.md")
        commit(repository, "docs: Add a search guide", "handbook/search-guide.md")
        commit(repository, "chore: Refresh generated assets", "handbook/assets.txt")
        git(repository, "tag", "v2.0.0")
        git(repository, "remote", "add", "origin", "https://github.com/example/doc-forge-demo.git")

        run(
            [
                "doc-forge",
                "release-notes",
                "--from",
                "v1.0.0",
                "--to",
                "v2.0.0",
                "--source",
                str(source),
                "--hide-housekeeping",
                "--highlight",
                "Faster handbook search",
            ]
        )
        invalid_range = subprocess.run(
            [
                "doc-forge",
                "release-notes",
                "--from",
                "missing-ref",
                "--to",
                "v2.0.0",
                "--source",
                str(source),
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        if invalid_range.returncode == 0 or "does not resolve" not in invalid_range.stderr:
            raise RuntimeError("An unknown Git ref should be rejected with a clear error")
        drafts = [path for path in (source / "releases").glob("*.md") if path.name != "index.md"]
        if len(drafts) != 1:
            raise RuntimeError(f"Expected one editable release draft, found {len(drafts)}")
        draft = drafts[0]
        markdown = draft.read_text(encoding="utf-8")
        for expected in ("Faster handbook search", "Features", "Fixes", "Breaking changes", "Other"):
            if expected.casefold() not in markdown.casefold():
                raise RuntimeError(f"Generated draft is missing {expected!r}")
        if "chore: Refresh generated assets" in markdown:
            raise RuntimeError("Housekeeping entries were not hidden")
        if "https://github.com/example/doc-forge-demo/commit/" not in markdown:
            raise RuntimeError("Supported GitHub repository did not produce commit links")

        with draft.open("a", encoding="utf-8") as draft_file:
            draft_file.write("\n\n## Maintainer note\n\nOur launch team welcomes this release.\n")
        output = Path(temporary) / "site"
        run(["doc-forge", "build", str(source), "--out", str(output)])

        history = source / "releases" / "index.md"
        release_page = draft.relative_to(source).with_suffix(".html")
        if not history.is_file() or not (output / "releases" / "index.html").is_file():
            raise RuntimeError("The release-history page was not included in the handbook")
        if not (output / release_page).is_file():
            raise RuntimeError("The dated release page was not published by the handbook build")
        release_html = (output / release_page).read_text(encoding="utf-8")
        for expected in (
            "class=\"content release-notes\"",
            "Faster handbook search",
            "Breaking changes",
            "Other changes",
            "Release history",
            'href="index.html">Release history</a>',
            "https://github.com/example/doc-forge-demo/commit/",
        ):
            if expected not in release_html:
                raise RuntimeError(f"Rendered release page is missing {expected!r}")
        history_html = (output / "releases" / "index.html").read_text(encoding="utf-8")
        if f'href="{release_page.name}"' not in history_html:
            raise RuntimeError("The published release history does not link to the release page")
        if ".release-notes h2" not in (output / "_docforge" / "style.css").read_text(encoding="utf-8"):
            raise RuntimeError("Release-page theme styles were not included in the handbook")
        open_release_page(output, release_page)

    print("Release-notes smoke passed: generated, edited, built, and opened a tagged release page.")


if __name__ == "__main__":
    main()
