# EPUB 示例手册

`book/` 是一份原创的中文离线阅读手册，包含入口页、两篇章节、本地 SVG 插图、列表、代码块和书内互链。文件组织如下：

```text
book/
├── doc-forge.toml
├── index.md
├── assets/
│   └── coastal-trail.svg
└── chapters/
    ├── prepare.md
    └── read-offline.md
```

`doc-forge.toml` 声明书名、作者、语言和章节顺序。每篇文档都是实际参与导出的 Markdown 源文件，插图由章节中的相对路径引用；导出内容是可导航的 EPUB 电子书。

在仓库根目录安装项目后，运行下面这条命令。使用 uv 时先运行 `uv sync`：

```sh
doc-forge epub examples/epub_export/book --output dist/山海之间的离线手册.epub
```

使用 uv 时可在前面加上 `uv run`。若尚未安装命令，可先运行 `python3 -m pip install .`。也可指定作者：

```sh
doc-forge epub examples/epub_export/book --author 文档工坊 --output dist/山海之间的离线手册.epub
```

生成后，将 `dist/山海之间的离线手册.epub` 导入 Apple Books、Thorium Reader、Calibre 或其他 EPUB 阅读器。可从阅读器目录跳转章节，点击章节之间的链接，并检查中文、插图和代码块。相对图片会随书打包；外部网页链接保持可点击，交互式网页控件不会在 EPUB 中运行。

也可以把 Markdown 文件逐一传入；文件顺序就是书中的章节顺序，输出路径可用 `-o`、`--out` 或 `--output` 指定：

```sh
doc-forge epub \
  examples/epub_export/book/index.md \
  examples/epub_export/book/chapters/prepare.md \
  examples/epub_export/book/chapters/read-offline.md \
  --title "山海之间的离线手册" --author "文档工坊示例组" \
  -o dist/山海之间的离线手册.epub
```

书籍标题、作者、语言和章节顺序也可在 `book/doc-forge.toml` 中设置。示例源文件位于 [`book/`](book/)；仓库中的 EPUB 冒烟脚本为 `scripts/smoke-epub-export.py`。

安装测试依赖和 Playwright Chromium 后，可以用真实 CLI 生成 EPUB 并自动检查章节顺序、可导航目录目标、书内链接，以及图片引用与打包文件是否对应：

```sh
uv sync --extra test
uv run playwright install chromium
uv run python scripts/smoke-epub-export.py
```
