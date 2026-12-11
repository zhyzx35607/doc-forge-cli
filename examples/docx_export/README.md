# Markdown 导出为 Word 示例

`示例.md` 是一份可直接导出的中文项目交接说明，包含多级标题、段落、有序和嵌套无序列表、表格、代码块及本地图片。它还包含两段独立的有序列表和一段从第三项开始的清单，便于检查编号是否保留。图片位于 `assets/`，路径相对于 Markdown 文件；导出时图片会嵌入 DOCX，生成的文件可以单独交给同事编辑。

在仓库根目录安装项目依赖后运行：

```sh
uv run doc-forge docx examples/docx_export/示例.md \
  -o dist/项目交接说明.docx \
  --title "项目交接说明" \
  --toc \
  --header "Doc Forge 文档工坊"
```

只需转换正文时，可运行：

```sh
uv run doc-forge docx examples/docx_export/示例.md -o dist/项目交接说明.docx
```

`-o`、`--out` 和 `--output` 均可指定输出文件。`--title` 设置文档属性中的标题和默认页眉；正文标题仍取自 Markdown。`--toc` 添加可跳转的目录，`--header` 可单独设置页眉文字。文档会应用中文标题样式并在页脚显示页码。更多参数见 `uv run doc-forge docx --help`。

本地图片推荐使用 PNG 或 JPEG；远程图片和 SVG 请先保存或转换为本地位图再引用。相对路径按 Markdown 所在目录解析，与运行命令时所在目录无关。代码块导出为可编辑文本，表格导出为 Word 表格。

在 Word 或 LibreOffice 中打开 `dist/项目交接说明.docx`，检查章节目录、标题层级、独立列表的编号、嵌套列表的缩进、表格、代码和图片。修改正文或表格并保存，再重新打开即可确认文档可继续编辑。需要刷新目录时，选择目录并使用文字处理软件的“更新目录”功能。示例输出无需提交到仓库。
