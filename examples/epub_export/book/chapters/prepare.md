# 出发前整理资料

一本便于离线阅读的电子书，最好先把内容整理成清楚的小章节。入口页说明这本书讲什么，其他 Markdown 文件按主题分开，图片放在手册目录之内。

## 整理书稿

在 `doc-forge.toml` 的 `nav_order` 中列出页面，就能明确章节顺序。相对路径链接会成为 EPUB 内部跳转，例如前往[阅读前检查](read-offline.md#阅读前检查)，也可以[回到手册首页](../index.md#章节导航)。

把示意图保存在 `assets/` 中，并从章节使用相对路径引用：

![沿海步道的简图](../assets/coastal-trail.svg)

### 确认资源路径

图片路径以当前 Markdown 文件所在目录为起点。例如本章位于 `chapters/` 中，`../assets/coastal-trail.svg` 会指向上一级目录中的插图。将图片和书稿一起保存，导出后只需携带生成的 EPUB 文件。

## 导出电子书

在仓库根目录执行这条命令；若已安装 Doc Forge，也可以去掉 `uv run`：

```sh
uv run doc-forge 电子书 examples/epub_export/book --output dist/山海之间的离线手册.epub
```

英文子命令 `epub` 同样可用。执行前也可以查看命令参数：

```sh
uv run doc-forge 电子书 --help
```

确认目录里有首页、图片和配置文件后，就可以[检查生成结果](read-offline.md#阅读前检查)。
