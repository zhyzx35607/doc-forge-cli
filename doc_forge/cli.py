"""Command line interface for Doc Forge."""

from __future__ import annotations

import argparse
import http.server
import socketserver
import tomllib
import webbrowser
from functools import partial
from pathlib import Path
from typing import Sequence

from doc_forge.render import build_site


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
    warnings = build_site(source, output, title, nav_order)
    for warning in warnings:
        print(f"Warning: {warning}")
    print(f"Built handbook in {output}")
    if args.serve:
        _serve(output)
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
    build.set_defaults(handler=_build)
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
