# Pack a handbook

Keep the source simple: Markdown chapters, local artwork, and a `doc-forge.toml` file beside them. List the pages in `nav_order` to set the chapter sequence and provide a title and author for the book.

## Add a little structure

Use headings to divide long chapters and fenced code blocks for commands readers may want to copy. The contents page links to every chapter, and Markdown links between pages become links inside the book.

```sh
doc-forge epub ./my-handbook --out ./my-handbook.epub \
  --title "Field Notes" --author "Sam Rivera"
```

Keep images beside the source and refer to them with relative paths. They travel inside the EPUB, so readers can view them without a connection.

## Check the result

Open the `.epub` file in a reader and follow a few contents and chapter links. If a page is missing, confirm that it is inside the handbook folder and that its path is spelled the same way in the link and navigation settings.

Continue to [read the book anywhere](read-anywhere.md).
