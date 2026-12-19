# 标题检查示例

这个目录提供 `heading-audit` 的最小可运行样例。

## 样例文件

- `正常.md` 的标题层级连续，检查应通过。
- `跳级.md` 从一级标题直接进入三级标题，检查应报告跳级。
- `重复.md` 包含两个同名的二级标题，检查应报告重复标题。

## 运行方式

在仓库根目录执行下面的命令，检查整个目录：

```sh
uv run doc-forge heading-audit examples/heading_audit
```

目录中包含两个故意保留问题的样例，因此命令预期返回状态码 `1`。若只检查正常样例，命令应返回 `0`：

```sh
uv run doc-forge heading-audit examples/heading_audit/正常.md
```

也可以分别检查问题样例，并把 Markdown 报告写入临时文件：

```sh
uv run doc-forge heading-audit examples/heading_audit/跳级.md
uv run doc-forge heading-audit examples/heading_audit/重复.md \
  --out "${TMPDIR:-/tmp}/标题检查报告.md"
```
