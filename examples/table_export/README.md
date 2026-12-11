# Markdown 表格批量导出示例

`documents/` 中的两份中文 Markdown 文档包含多个表格、重复标题、无标题表格、空单元格、行内代码、中文逗号和引号内容，可用于检查 CSV 导出与回读。

在仓库根目录执行目录批量导出：

```sh
python -m doc_forge.cli table-export examples/table_export/documents -o /tmp/table-export
```

输出文件名由源文件名和表格标题组成。重复标题会按出现顺序添加 `-2` 等序号；没有标题的表格使用 `表格-N`。不同源文件的相同标题会保留各自的源文件名前缀。

指定单个文档时，将目录参数换成具体的 `.md` 文件。选择单张表格的命令参数及输出文件可通过 `python -m doc_forge.cli table-export --help` 查看。

`/tmp/table-export/` 会包含对应的独立 CSV 文件，可用电子表格软件打开，或用 Python `csv` 模块按 UTF-8 编码回读。
