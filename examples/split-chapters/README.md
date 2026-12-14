# Markdown 长文拆分示例

本示例演示按二级标题拆分单篇 Markdown。输入文档包含重名章节标题、跨章节锚点引用、本地 SVG 图片，以及代码围栏中的伪标题。

## 预览与应用

在仓库根目录运行。先复制输入样稿到临时目录并预览；默认只显示拆分计划，不修改源文档或生成文件：

```sh
demo_dir="$(mktemp -d)"
cp -R examples/split-chapters/输入/. "$demo_dir/输入"

doc-forge split-chapters "$demo_dir/输入/北岸巡护指南.md" \
  --out "$demo_dir/拆分结果" --level 2
```

确认预览中的章节标题和顺序后，明确加上 `--apply` 写出结果：

```sh
doc-forge split-chapters "$demo_dir/输入/北岸巡护指南.md" \
  --out "$demo_dir/拆分结果" --level 2 --apply
```

`--level 2` 选择二级标题（`##`）作为拆分边界。生成的 `拆分结果/chapters/` 保存各章 Markdown，`拆分结果/index.md` 是汇总章节链接的目录页；源文档和原有插图仍在输入目录中。需要调整章节粒度时，可更改标题层级参数，并先重新预览。

## 输入样稿

```text
输入/
├── 北岸巡护指南.md
└── assets/
    └── 北岸路线.svg
```

`输入/北岸巡护指南.md` 中有两个“行前准备”标题，正文引用其他章节，并通过相对路径引用本地图片。代码块里的 `## 这只是示例代码中的伪标题` 不应被当作章节边界。

与 `move-doc` 不同，本命令拆分一篇文档并创建章节目录页，不移动或删除源文件；`move-doc` 则迁移已有的单个 Markdown 文件并更新项目内引用，不会拆分文档。
