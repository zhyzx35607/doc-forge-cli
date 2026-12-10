# Markdown 导出为 Word

从仓库根目录运行以下命令，生成可继续编辑的 DOCX 文件：

```sh
uv run doc-forge docx examples/docx_export/示例.md -o dist/示例.docx
```

导出会保留标题层级、段落、有序与无序列表、表格、链接、行内格式和代码块。Word 中可以继续修改文字、列表与表格。示例文档覆盖了这些格式，可用 Word、LibreOffice 或其他 DOCX 阅读器检查。
