# 在没有网络的地方阅读

EPUB 是一个包含章节、导航和资源的电子书文件。生成完成后，把 `.epub` 文件导入阅读器，就可以在旅途中离线阅读。

## 阅读前检查

先打开目录并跳转到任一章节，再试试本章前往[资料整理](prepare.md#整理书稿)的互链。图片应直接显示，代码应保留为可选取的文字。若跳转失败，请检查 Markdown 链接路径与文件名是否一致。

例如，查看导出命令时可以复制下面的代码：

```sh
uv run doc-forge epub examples/epub_export/book --title 示例手册 --output dist/示例手册.epub
```

## 在设备上打开

电脑上可以使用 Apple Books、Thorium Reader 或 Calibre；手机和平板可从文件管理器将 EPUB 分享到电子书应用。不同阅读器的目录按钮位置可能不同，但 EPUB 导航会列出各个章节。

外部网页链接会保留为可点击链接，打开时需要网络。例如可查阅 [W3C EPUB 3 规范](https://www.w3.org/TR/epub-33/)。需要交互式网页功能时，可[返回首页](../index.md#出发前检查)，在浏览器中打开原始手册。
