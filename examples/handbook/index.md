# Field Guide to Doc Forge

Welcome to a small, practical handbook built with **Doc Forge**. It is a plain folder of Markdown pages, images, and other local assets, ready to travel with you.

- [Make your first build](guides/first-build.md)
- [Publish and share the handbook](guides/publishing.md)
- [Add an OpenAPI reference](guides/api-reference.md)
- [Markdown reference](reference/markdown.md)

## Why an offline handbook?

A static handbook is easy to archive and share. Once built, its pages, search, styles, and images stay together; it needs no hosted service or account.

```sh
uv run doc-forge build examples/handbook --out dist/handbook
```
