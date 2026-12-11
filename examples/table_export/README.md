# Markdown 表格批量导出示例

`documents/` 中的两份中文 Markdown 文档包含多个表格、重复标题、无标题表格、空单元格、行内代码、中文逗号、引号和单元格内换行。这些文件可直接用于检查 CSV 导出与回读。

在仓库根目录执行目录批量导出：

```sh
uv run table-export examples/table_export/documents --out .tmp/table-export
```

命令递归查找 `.md`、`.markdown` 和 `.mdown` 文件，并为每张表格写出一个 UTF-8 CSV。传入单篇文档时只处理该文件：

```sh
uv run table-export examples/table_export/documents/交付计划.md --out .tmp/交付计划表格
uv run table-export examples/table_export/documents/交付计划.md --table "验收步骤" --out .tmp/验收步骤
uv run table-export examples/table_export/documents/交付计划.md --table 2 --out .tmp/第二张表
```

`--table` 可以重复使用。数字是文档内从 1 开始的表格序号，标题会匹配该文档中同名的所有表格。没有表格的 Markdown 文档会被跳过；如果指定的标题或序号没有匹配项，命令会返回错误。

输出文件名由源文件名和表格标题组成。重复标题按出现顺序添加 `-2`、`-3` 等序号；没有标题的表格使用 `表格-N`。批量处理多个源文件时，文件名前会加入相对路径，避免同名表格覆盖。示例目录预期生成：

```text
交付计划-发布清单.csv
交付计划-发布清单-2.csv
交付计划-验收步骤.csv
地区调研-表格-1.csv
地区调研-发布清单.csv
```

CSV 保留表头、空单元格、中文和换行。行内代码保留代码文字并去除反引号，带逗号或双引号的内容由 CSV 规则自动引用和转义。可用电子表格软件打开，或用 Python 标准库回读：

```sh
uv run python - <<'PY'
import csv
from pathlib import Path

for path in sorted(Path(".tmp/table-export").glob("*.csv")):
    with path.open(encoding="utf-8", newline="") as csv_file:
        rows = list(csv.reader(csv_file))
    print(path.name, "表头", rows[0], "数据行", len(rows) - 1)
PY
```
