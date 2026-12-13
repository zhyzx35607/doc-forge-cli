# Markdown 标题目录示例

`示例文档.md` 展示了一级至三级标题。运行以下命令可预览目录、导出单独目录文件，或将目录插入文档副本：

```sh
demo_dir="$(mktemp -d)"
cp examples/heading_index/示例文档.md "$demo_dir/示例文档.md"

# 预览，原文保持不变。
doc-forge toc "$demo_dir/示例文档.md"

# 单独写入指定的 Markdown 文件。
doc-forge toc "$demo_dir/示例文档.md" --out "$demo_dir/目录.md"

# 在副本中插入目录；再次运行会替换已生成的目录。
doc-forge toc "$demo_dir/示例文档.md" --in-place
```

输出示例：

```markdown
## 目录

- [离线交付指南](#离线交付指南)
  - [交付前准备](#交付前准备)
    - [整理文档](#整理文档)
    - [检查素材](#检查素材)
  - [打包与分享](#打包与分享)
    - [离线打开](#离线打开)
```

省略 `--out` 和 `--in-place` 时命令只预览。使用 `--out` 生成的独立目录文件会通过相对链接跳回源文档；默认最多收录三级标题，可用 `--max-depth 1` 至 `--max-depth 6` 调整范围。原文写回使用明确的 `--in-place` 选项。
