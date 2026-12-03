# Doc Forge

Doc Forge turns a folder of Markdown into a readable, searchable handbook that runs as a static site. Pages, search, syntax highlighting, and copied assets work together without a hosted service.

## Quickstart

Install [uv](https://docs.astral.sh/uv/), then from this repository run:

```sh
uv sync
uv run doc-forge build examples/handbook --out dist/handbook --serve
```

Doc Forge builds the handbook, starts a local server, and opens it in your browser. Press Ctrl-C to stop the server. To build without serving, omit `--serve`, then open `dist/handbook/index.html`.

## Your own handbook

Put Markdown files in a folder, keep images and other assets alongside them, then build it:

```sh
uv run doc-forge build ./my-handbook --out ./dist/my-handbook
```

The folder tree becomes the handbook navigation. Relative Markdown links are converted to page links, heading links receive stable anchors, and local images/assets are copied. The build reports broken local links so you can repair them before sharing. The generated site includes local phrase search and a ZIP download.

An optional `doc-forge.toml` in the source folder sets the title and page order:

```toml
title = "Operations Handbook"
nav_order = ["index.md", "setup/installation.md", "reference/commands.md"]
```

Navigation paths are relative to the source folder; pages not listed still appear after the ordered pages. With no config, the source folder name is used as the title and pages are sorted by path.

Generated links are relative, so the handbook can be moved under any URL path. It can also be opened from disk in browsers that allow local page assets. For predictable behavior across browsers, use `--serve` or any static file server.

## Development

```sh
uv sync --extra test
uv run playwright install chromium
uv run pytest
uv run python scripts/browser_smoke.py --source examples/handbook
uv build
```
