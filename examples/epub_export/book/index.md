# 山海之间的离线手册

这本小手册记录一次沿海步道的周末行程，也演示如何把 Markdown 资料带进电子书阅读器。全书包含中文章节、本地插图、命令代码和书内跳转；导出后无需联网即可阅读。

![海边山路通向一本打开的书](assets/coastal-trail.svg)

## 章节导航

- [出发前整理资料](chapters/prepare.md)：安排章节顺序、图片和可复制的命令。
- [在没有网络的地方阅读](chapters/read-offline.md)：检查电子书并在不同设备上打开。

从[整理资料](chapters/prepare.md#整理书稿)开始，或直接查看[离线阅读步骤](chapters/read-offline.md#阅读前检查)。

## 出发前检查

准备好 Markdown 文档目录后，在项目根目录运行下面这条命令：

```sh
uv run doc-forge epub examples/epub_export/book --title 示例手册 --output dist/示例手册.epub
```

可以在 `doc-forge.toml` 中设置书名、作者和章节顺序。生成文件放在 `dist/示例手册.epub`，可复制到手机、平板或电子书阅读器。
