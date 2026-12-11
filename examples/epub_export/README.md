# EPUB 示例手册

`book/` 是一份原创的中文离线阅读手册，包含入口页、两篇章节、多级标题、本地 SVG 插图、有序与无序列表、代码块和书内互链。文件组织如下：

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
doc-forge 电子书 examples/epub_export/book --output dist/山海之间的离线手册.epub
```

使用 uv 时可在前面加上 `uv run`。若尚未安装命令，可先运行 `python3 -m pip install .`。中文子命令 `电子书` 和英文子命令 `epub` 等效。也可指定书名和作者：

```sh
doc-forge 电子书 examples/epub_export/book \
  --title "山海之间的离线手册" --author "文档工坊示例组" \
  --output dist/山海之间的离线手册.epub
```

目录模式按 `book/doc-forge.toml` 中的 `nav_order` 排序，未列出的 Markdown 按路径接在后面。输出文件应放在书稿目录之外；命令会自动创建 `dist/` 等上级目录。

生成后，将 `dist/山海之间的离线手册.epub` 导入 Apple Books、Thorium Reader、Calibre 或其他 EPUB 阅读器。可从阅读器目录跳转章节和小节，点击章节之间的链接，并检查中文、插图和代码块。相对图片会随书打包；外部网页链接保持可点击，交互式网页控件不会在 EPUB 中运行。

只导出一篇文档时，直接传入 Markdown 路径：

```sh
doc-forge 电子书 examples/epub_export/book/chapters/prepare.md \
  --title "出发前整理资料" -o dist/出发前整理资料.epub
```

单篇模式会打包该文档引用的本地图片；省略 `--title` 时，书名取第一个一级标题。只收录传入的文档，因此本示例中的跨章节链接需要用下面的多文件或目录模式才能完整阅读。

也可以把 Markdown 文件逐一传入；文件顺序就是书中的章节顺序，输出路径可用 `-o`、`--out` 或 `--output` 指定：

```sh
doc-forge 电子书 \
  examples/epub_export/book/index.md \
  examples/epub_export/book/chapters/prepare.md \
  examples/epub_export/book/chapters/read-offline.md \
  --title "山海之间的离线手册" --author "文档工坊示例组" \
  -o dist/山海之间的离线手册.epub
```

多文件模式按参数顺序成书，可以调整上述三个文件的位置来改变章节顺序；配置中的 `nav_order` 不会覆盖命令行顺序。书籍标题、作者、语言和目录模式的章节顺序也可在 `book/doc-forge.toml` 中设置。示例源文件位于 [`book/`](book/)，完整中文帮助见 `doc-forge 电子书 --help`。

阅读器中建议核对以下内容：

1. 目录依次列出“山海之间的离线手册”“出发前整理资料”“在没有网络的地方阅读”，并包含二级、三级标题。
2. 从“整理书稿”跳转到“阅读前检查”，再通过书内链接返回。
3. 首页和“整理书稿”中的沿海步道插图可离线显示，代码块与列表可正常阅读。

安装测试依赖和 Playwright Chromium 后，可运行仓库中的冒烟脚本，用真实 CLI 生成 EPUB 并自动检查章节顺序、目录跳转目标、书内链接，以及图片引用与打包文件是否对应：

```sh
uv sync --extra test
uv run playwright install chromium
uv run python scripts/smoke-epub-export.py
```
