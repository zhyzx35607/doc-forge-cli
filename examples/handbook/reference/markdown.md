# Markdown reference

Doc Forge renders common Markdown elements and creates a compact local search index from page text.

## Code examples

Fenced code blocks include syntax highlighting:

```python
from pathlib import Path

handbook = Path("examples/handbook")
print(f"Building {handbook}")
```

## Search

Use the search box to find a phrase across all pages. Search runs in your browser against the handbook's local index, so it also works without an internet connection.

## Relative links

Link between source pages with relative paths, such as [the first-build guide](../guides/first-build.md). The built site updates that target to the corresponding HTML page.
