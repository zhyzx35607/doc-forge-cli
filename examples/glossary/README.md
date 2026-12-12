# Markdown 术语表示例

`documents/` 是一组小型中文运维文档，包含标题中的术语、加粗定义和正文中的普通提及。`terms.txt` 每行一个待查术语，可直接交给 `--terms-file`。

从仓库根目录运行自动提取：

```sh
uv run doc-forge glossary examples/glossary/documents
```

也可以只检索自定义术语并导出 Markdown 术语表：

```sh
uv run doc-forge glossary examples/glossary/documents \
  --terms-file examples/glossary/terms.txt \
  --out 术语表.md
```

导出的条目会列出术语出现位置和上下文；来源链接指向原 Markdown 文档及对应标题，便于回到流程说明核对用法。需要临时增加术语时，可以重复使用 `--term`：

```sh
uv run doc-forge glossary examples/glossary/documents \
  --terms-file examples/glossary/terms.txt \
  --term 服务负责人
```
