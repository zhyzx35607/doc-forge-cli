# EPUB 示例手册

`book/` 是一份原创的中文离线阅读手册，包含章节目录、书内互链、本地 SVG 插图和可复制的代码块。入口页位于 `book/index.md`，两篇章节位于 `book/chapters/`，插图位于 `book/assets/coastal-trail.svg`，`book/doc-forge.toml` 则声明书籍信息和章节顺序。它展示如何把已有 Markdown 文档目录导出为 EPUB 3 文件；导出内容仍是可阅读的电子书，不会把网页截图打包成书。

在仓库根目录安装项目后，运行下面这条命令。使用 uv 时先运行 `uv sync`：

```sh
doc-forge epub examples/epub_export/book --title 示例手册 --output dist/示例手册.epub
```

使用 uv 时可在前面加上 `uv run`。若尚未安装命令，可先运行 `python3 -m pip install .`。也可指定作者：

```sh
doc-forge epub examples/epub_export/book --title 示例手册 --author 文档工坊 --output dist/示例手册.epub
```

生成后，将 `dist/示例手册.epub` 导入 Apple Books、Thorium Reader、Calibre 或其他 EPUB 阅读器。可从阅读器目录跳转章节，点击章节之间的链接，并检查中文、插图和代码块。相对图片会随书打包；外部网页链接保持可点击，交互式网页控件不会在 EPUB 中运行。

书籍标题、作者、语言和章节顺序也可在 `book/doc-forge.toml` 中设置。示例源文件位于 [`book/`](book/)；仓库中的 EPUB 冒烟脚本为 `scripts/smoke-epub-export.py`。

安装测试依赖和 Playwright Chromium 后，可以用真实 CLI 生成 EPUB 并自动检查章节顺序、可导航目录目标、书内链接，以及图片引用与打包文件是否对应：

```sh
uv sync --extra test
uv run playwright install chromium
uv run python scripts/smoke-epub-export.py
```
