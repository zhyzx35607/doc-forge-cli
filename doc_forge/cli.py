"""Command line interface for Doc Forge."""

from __future__ import annotations

import argparse
import http.server
import socketserver
import tomllib
import webbrowser
from collections.abc import Sequence
from functools import partial
from pathlib import Path

from doc_forge.diff import compare_builds, render_markdown, render_terminal
from doc_forge.publish import publish
from doc_forge.render import build_site
from doc_forge.release_notes import create_release_notes


def _read_config(source: Path) -> tuple[str, list[str] | None]:
    config_path = source / "doc-forge.toml"
    if not config_path.is_file():
        return source.name.replace("-", " ").replace("_", " ").title(), None

    with config_path.open("rb") as config_file:
        config = tomllib.load(config_file)
    title = config.get("title", source.name.title())
    nav_order = config.get("nav_order")
    if not isinstance(title, str) or not title.strip():
        raise ValueError(f"{config_path}: title must be a non-empty string")
    if nav_order is not None and (
        not isinstance(nav_order, list) or any(not isinstance(item, str) for item in nav_order)
    ):
        raise ValueError(f"{config_path}: nav_order must be a list of Markdown paths")
    return title.strip(), nav_order


def _serve(output: Path) -> None:
    handler = partial(http.server.SimpleHTTPRequestHandler, directory=str(output.resolve()))
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler) as server:
        server.daemon_threads = True
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        print(f"Serving handbook at {url} (press Ctrl-C to stop)")
        webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped server.")


def _build(args: argparse.Namespace) -> int:
    source = args.source.resolve()
    output = args.out.resolve()
    if not source.is_dir():
        raise ValueError(f"Markdown source directory does not exist: {source}")

    title, nav_order = _read_config(source)
    warnings = build_site(source, output, title, nav_order, args.reader_notes)
    for warning in warnings:
        print(f"Warning: {warning}")
    print(f"Built handbook in {output}")
    if args.serve:
        _serve(output)
    return 0


def _read_author(source: Path) -> str:
    config_path = source / "doc-forge.toml"
    if not config_path.is_file():
        return "Unknown author"

    with config_path.open("rb") as config_file:
        config = tomllib.load(config_file)
    author = config.get("author", "Unknown author")
    if not isinstance(author, str) or not author.strip():
        raise ValueError(f"{config_path}: author must be a non-empty string")
    return author.strip()


def _publish(args: argparse.Namespace) -> int:
    source = args.source.resolve()
    output = args.out.resolve()
    if not source.is_dir():
        raise ValueError(f"Markdown source directory does not exist: {source}")

    configured_title, _ = _read_config(source)
    title = args.title.strip() if args.title else configured_title
    author = args.author.strip() if args.author else _read_author(source)
    if not title:
        raise ValueError("--title must be a non-empty string")
    if not author:
        raise ValueError("--author must be a non-empty string")

    cover = args.cover.resolve() if args.cover else None
    if cover is not None and not cover.is_file():
        raise ValueError(f"Cover image does not exist: {cover}")

    formats = ("html", "pdf", "epub") if args.format == "all" else (args.format,)
    messages = publish(source, output, formats, title, author, cover, args.page_size)
    for message in messages:
        print(message)
    return 0


def _diff(args: argparse.Namespace) -> int:
    old = args.old.resolve()
    new = args.new.resolve()
    if not old.is_dir():
        raise ValueError(f"Old handbook build directory does not exist: {old}")
    if not new.is_dir():
        raise ValueError(f"New handbook build directory does not exist: {new}")

    report = compare_builds(old, new)
    render = render_markdown if args.format == "markdown" else render_terminal
    output = render(report)
    if args.out:
        report_path = args.out.resolve()
        report_path.write_text(output, encoding="utf-8")
        print(f"Wrote handbook diff to {report_path}")
    else:
        print(output, end="" if output.endswith("\n") else "\n")
    return 0


def _release_notes(args: argparse.Namespace) -> int:
    source = args.source.resolve()
    if not source.is_dir():
        raise ValueError(f"Markdown source directory does not exist: {source}")

    draft = create_release_notes(
        source,
        args.from_ref,
        args.to_ref,
        hide_housekeeping=args.hide_housekeeping,
        highlights=args.highlight,
    )
    print(f"Wrote release notes draft to {draft}")
    return 0


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="doc-forge",
        description="Build a searchable, offline handbook from a Markdown folder.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="build a static handbook")
    build.add_argument("source", type=Path, help="folder containing Markdown pages")
    build.add_argument("--out", required=True, type=Path, help="generated site directory")
    build.add_argument("--serve", action="store_true", help="serve the handbook locally after building")
    build.add_argument(
        "--reader-notes",
        action="store_true",
        help="include browser-local bookmarks and personal notes in the handbook",
    )
    build.set_defaults(handler=_build)

    publication = commands.add_parser("publish", help="publish a handbook as HTML, PDF, or EPUB")
    publication.add_argument("source", type=Path, help="folder containing Markdown pages")
    publication.add_argument("--format", choices=("html", "pdf", "epub", "all"), default="all")
    publication.add_argument("--out", required=True, type=Path, help="directory for the published files")
    publication.add_argument("--title", help="publication title, defaulting to doc-forge.toml")
    publication.add_argument("--author", help="publication author, defaulting to doc-forge.toml")
    publication.add_argument("--cover", type=Path, help="optional local cover image")
    publication.add_argument("--page-size", default="A4", help="PDF page size, such as A4 or Letter")
    publication.set_defaults(handler=_publish)

    diff = commands.add_parser("diff", help="compare two generated handbook builds")
    diff.add_argument("old", type=Path, help="older generated handbook directory")
    diff.add_argument("new", type=Path, help="newer generated handbook directory")
    diff.add_argument(
        "--format", choices=("terminal", "markdown"), default="terminal",
        help="report format (default: terminal)",
    )
    diff.add_argument("--out", type=Path, help="write the report to a file instead of stdout")
    diff.set_defaults(handler=_diff)

    release_notes = commands.add_parser(
        "release-notes", help="draft release notes from commits between two Git refs"
    )
    release_notes.add_argument("--from", dest="from_ref", required=True, help="starting Git ref (exclusive)")
    release_notes.add_argument("--to", dest="to_ref", required=True, help="ending Git ref (inclusive)")
    release_notes.add_argument(
        "--source", type=Path, default=Path.cwd(),
        help="handbook directory for the release page (default: current directory)",
    )
    release_notes.add_argument(
        "--hide-housekeeping", action="store_true",
        help="omit housekeeping commits from the draft",
    )
    release_notes.add_argument(
        "--highlight", action="append", default=[], metavar="TEXT",
        help="add a human-written release highlight (repeatable)",
    )
    release_notes.set_defaults(handler=_release_notes)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = make_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (OSError, ValueError, tomllib.TOMLDecodeError) as error:
        parser.error(str(error))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
