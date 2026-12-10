# PDF 导出示例

`长文示例.md` 是一份原创的中文离线交付指南，包含本地图片、层级标题、正文内链、约 50 行跨页检查表，以及中英文代码示例。图片文件名含空格和中文，可检查相对资源路径解析。代码示例还包含不可断长字符串与超长代码行，便于检查打印排版。

在仓库根目录安装项目后运行：

```sh
doc-forge pdf examples/pdf_export/长文示例.md -o .tmp/长文示例.pdf --title '离线文档交付指南' --page-size A4 --margin 20mm
```

纸张支持 A3、A4、A5、Letter 和 Legal，例如用 `--page-size 'A4 landscape'` 指定横向页面。`--margin` 接受 CSS 长度，例如 `--margin 15mm`、`--margin 0.75in` 或 `--margin '15mm 20mm'`；`--font` 可指向本地 TTF、OTF、TTC 或 OTC 中文字体文件。查看具体用法可运行 `doc-forge pdf --help`。

生成文件不纳入版本控制。用 `pdfinfo` 查看页数和页面尺寸，用 `pdftotext` 检查标题及中文段落，再在 PDF 阅读器中点击目录条目并逐层检查书签定位。浏览跨页检查表，确认续页表头和行内容完整；查看流程图是否显示，并检查长代码行的首尾都能阅读。

确认机器已安装项目的 Python 依赖、WeasyPrint 所需的系统渲染库和中文字体后，断开网络，再次运行生成命令并打开 PDF。图片和指定字体使用本地文件，不需要远程资源。
