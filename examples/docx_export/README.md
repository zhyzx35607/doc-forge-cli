# Markdown 导出为 Word

在仓库根目录运行以下命令，生成带目录和项目页眉的可编辑 DOCX 文件：

```sh
uv run doc-forge docx examples/docx_export/示例.md \
  --out dist/项目交接说明.docx \
  --title "项目交接说明" \
  --toc \
  --header "Doc Forge 文档工坊"
```

示例包含多级标题、段落、有序和无序列表、表格、代码块以及本地图片。图片路径相对于 `示例.md`，文件随源示例一起保存在 `assets/` 中。导出的 Word 文档使用中文标题样式，页眉显示指定文字，页脚含页码；章节标题按分页规则排版。

在 Word 或 LibreOffice 中打开文件后，可更新目录，再检查分页、表格和图片。`--title` 设置文档标题，`--toc` 插入可更新的目录域，`--header` 设置页眉内容。查看全部参数可运行 `uv run doc-forge docx --help`。
