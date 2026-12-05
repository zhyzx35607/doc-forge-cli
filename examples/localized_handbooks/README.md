# Build the translated handbook

The English and Chinese pages are ordinary Markdown files. `doc-forge.toml` maps each language folder and connects equivalent pages with stable IDs. Omit a locale from a page table while its translation is unavailable. Navigation labels are optional and can be supplied for each locale.

From the repository root, build and serve the example with:

```sh
doc-forge build examples/localized_handbooks --out dist/localized-handbook --serve
```

The output has one folder per locale. Relative Markdown links stay in their current locale, while the language switcher follows the same page ID when a translation exists.
