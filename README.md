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

## Generate an API handbook

Turn an OpenAPI 3.0 or 3.1 document into an editable handbook, then build it as a browsable site:

```sh
uv run doc-forge openapi examples/openapi_handbook/openapi.yaml \
  --out /tmp/trailhead-handbook --base-url https://api.example.test/v1
uv run doc-forge build /tmp/trailhead-handbook --out dist/trailhead-handbook --serve
```

Generated Markdown groups endpoints by tag, preserves the contract's descriptions and examples, links local schemas, and includes copyable curl examples. Values synthesized when the specification does not supply an example are labeled as such. Credentials remain placeholders, and Doc Forge does not call the API. Edit the generated Markdown and rebuild it like any other handbook. External schema references are listed in the generation report without fetching or guessing their contents. See the [OpenAPI handbook quickstart](examples/openapi_handbook/README.md) and the CC0-licensed [sample specification](examples/openapi_handbook/openapi.yaml).

## Add an OpenAPI reference to an existing handbook

Generate endpoint pages from a local OpenAPI 3.x JSON or YAML document, then build the handbook as usual:

```sh
uv run doc-forge api-reference examples/api-reference/openapi.yaml \
  --handbook examples/handbook --base-url https://api.example.test/v1
uv run doc-forge build examples/handbook --out dist/handbook
```

The reference is written under `examples/handbook/api-reference/` and joins the handbook navigation on the next build. Each endpoint page includes its documented parameters, request and response details, examples, linked schemas, and a copyable curl command. The base URL only changes the displayed curl command; Doc Forge never calls the API or adds credentials. Re-running the command refreshes the generated `api-reference/` section and leaves the rest of the handbook intact. See [the API reference quickstart](examples/handbook/guides/api-reference.md) and the CC0-licensed [sample API](examples/api-reference/openapi.yaml).

An optional `doc-forge.toml` in the source folder sets the title and page order:

```toml
title = "Operations Handbook"
author = "Operations Team"
version = "2.4.0"
nav_order = ["index.md", "setup/installation.md", "reference/commands.md"]
```

Navigation paths are relative to the source folder; pages not listed still appear after the ordered pages. With no config, the source folder name is used as the title and pages are sorted by path.

Generated links are relative, so the handbook can be moved under any URL path. It can also be opened from disk in browsers that allow local page assets. For predictable behavior across browsers, use `--serve` or any static file server.

## Reader notes

Authors can include a compact bookmarks and personal-notes panel when building the HTML handbook:

```sh
uv run doc-forge build ./my-handbook --out ./dist/my-handbook --reader-notes --serve
```

Readers can bookmark headings and attach notes to a page or heading. These personal annotations are kept separate from the authored handbook and saved in browser-local storage; there is no account or backend. They remain in that browser profile for the same handbook address. Browser storage is scoped to the address, including a local server's port, so reopen it at the same URL to see the saved notes. Use the panel's JSON export and import to move them to another browser profile, or export readable Markdown with links back to the handbook. Markdown links are relative to the handbook directory.

Browser behavior for local files (`file://`) varies, including whether local storage and imports are available. For reliable saving and transferring, serve the generated folder with `--serve` or a static file server. A local server still keeps notes in the reader's browser and does not send them to a service.

## Review changes between builds

Compare two generated handbooks before sharing an update:

```sh
uv run doc-forge diff ./dist/handbook-v1 ./dist/handbook-v2
uv run doc-forge diff ./dist/handbook-v1 ./dist/handbook-v2 --format markdown > handbook-diff.md
```

The report lists added, removed, renamed, and changed pages with concise text snippets; Markdown output can be included in release notes.

## Release notes from Git tags

Create an editable release draft from two local refs while working in a handbook's Git repository:

```sh
uv run doc-forge release-notes --from v2.3.0 --to v2.4.0 --source ./handbook \
  --highlight "Faster handbook search" --hide-housekeeping
```

Doc Forge groups conventional commits into features, fixes, and breaking changes, and leaves other commits in a review section. It adds commit links when the repository has a supported `origin` URL. Edit the dated Markdown page in `handbook/releases/`; the linked `handbook/releases/index.md` keeps the release history. The normal build publishes both pages:

```sh
uv run doc-forge build ./handbook --out ./dist/handbook
```

## Publish formats

Use `publish` to create the searchable HTML handbook, a PDF, an EPUB, or all three in one offline build:

```sh
uv run doc-forge publish examples/handbook --format html --out dist/handbook
uv run doc-forge publish examples/handbook --format pdf --out dist/print --page-size A4
uv run doc-forge publish examples/handbook --format epub --out dist/reader
uv run doc-forge publish examples/handbook --format all --out dist/publication
```

Set publication metadata and a local cover image with `--title`, `--author`, and `--cover`. For example:

```sh
uv run doc-forge publish ./my-handbook --format pdf --out ./dist/print \
  --title "Operations Handbook" --author "Operations Team" \
  --cover ./my-handbook/assets/cover.png --page-size Letter
```

The source folder's `doc-forge.toml` title, author, version, and navigation order apply by default. The generated documents include source version and build metadata. Publishing uses the same local Markdown and asset files as the HTML build. Install the project dependencies once, then the build itself needs no hosted service or network access.

## Read a handbook as an EPUB

Create a single EPUB 3 book from a handbook folder:

```sh
uv run doc-forge epub ./my-handbook --out handbook.epub \
  --title "Operations Handbook" --author "Operations Team"
```

The EPUB follows `nav_order` and includes a linked contents page, chapter links, local images, and readable code blocks. Set the title and author in `doc-forge.toml`, or override them with `--title` and `--author` as shown above. No hosted site is needed.

On a desktop, open `handbook.epub` in Apple Books, Thorium Reader, or Calibre. On an iPhone or iPad, save the file to Files and choose Share, then Books. On Android, open or import the file with Google Play Books or another EPUB reader.

Interactive embeds and scripts are replaced with this notice in the EPUB: “Interactive content is unavailable in this EPUB. Open the handbook in a web browser to use it.” Include a link to the original destination when readers need that interaction.

The illustrated source handbook is in [`examples/epub_export`](examples/epub_export). To build it and run the archive and browser smoke check, install the test extra and Chromium first:

```sh
uv sync --extra test
uv run playwright install chromium
uv run doc-forge epub examples/epub_export --out /tmp/doc-forge-field-guide.epub
uv run python scripts/smoke-epub-export.py
```

## Development

```sh
uv sync --extra test
uv run playwright install chromium
uv run pytest
uv run python scripts/browser_smoke.py --source examples/handbook --reader-notes
uv run python scripts/smoke-api-reference.py
uv build
```
