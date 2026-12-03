# Make your first build

Doc Forge reads a folder of Markdown and writes a complete static site.

## Build the handbook

From the project root, run:

```sh
uv run doc-forge build examples/handbook --out dist/handbook
```

Open `dist/handbook/index.html` in a browser. You can also run the command with `--serve` to start a temporary local web server and open the result automatically.

## Organize pages

Use folders to group related pages. Doc Forge mirrors that structure in the handbook navigation and keeps relative links between pages working.

```text
handbook/
├── index.md
├── guides/
│   └── first-build.md
└── assets/
    └── diagram.svg
```

Put a `doc-forge.toml` beside your Markdown files to set a title and navigation order. Paths in `nav_order` are relative to that folder.

## Heading links

Every heading has a linkable ID. Link to a heading with its generated anchor, for example [organize pages](#organize-pages). This is handy when sharing a precise section.
