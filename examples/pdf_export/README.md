# PDF 导出示例

`长文示例.md` 是一份原创的中文离线交付指南，包含本地图片、层级标题、正文内链、50 行跨页检查表，以及中英文代码示例。附录包含有意重复和跳级的标题，可检查目录与书签是否保留独立落点。图片文件名含空格和中文，可检查相对资源路径解析。代码示例还包含不可断长字符串与超长代码行，便于检查打印排版。

在仓库根目录安装项目后运行：

```sh
doc-forge pdf examples/pdf_export/长文示例.md -o .tmp/长文示例.pdf --title '离线文档交付指南' --page-size A4 --margin 20mm
```

纸张支持 A3、A4、A5、Letter 和 Legal，例如用 `--page-size 'A4 landscape'` 指定横向页面。`--margin` 接受 CSS 长度，例如 `--margin 15mm`、`--margin 0.75in` 或 `--margin '15mm 20mm'`；`--font` 可指向本地 TTF、OTF、TTC 或 OTC 中文字体文件。查看具体用法可运行 `doc-forge pdf --help`。

生成文件不纳入版本控制。先检查页面和文本：

```sh
pdfinfo .tmp/长文示例.pdf
pdftotext -layout .tmp/长文示例.pdf .tmp/长文示例.txt
```

在 PDF 阅读器中复核：

- 点击目录中的“交付检查表”，再展开书签并选择“字体准备”，确认落在对应标题附近。
- 点击附录的三个正文链接，确认两个“验收记录”各有独立落点，跳级的五级标题也能访问。
- 浏览检查表的续页，确认重复表头、首尾行与中文内容完整。
- 查看本地流程图是否显示、文字是否清晰；检查长代码末尾的 `报告.pdf`、`PRINTABLEEND` 都在纸张内。

确认机器已安装项目的 Python 依赖、WeasyPrint 所需的系统渲染库和中文字体后，断开网络，再次运行生成命令并打开 PDF。图片和指定字体使用本地文件，不需要远程资源。

## 实测记录

本次验证环境为 WeasyPrint 70.0、Pango 1.52.1、Fontconfig 2.15.0、Poppler 24.02.0、pypdf 7.2.0、fonttools 4.69.1。普通导出产物 `.tmp/artifacts/中文长文.pdf` 与断网产物 `.tmp/artifacts/中文长文-断网.pdf` 均为 A4 共 7 页；已检查中文文本提取、字体嵌入和本地图片。阅读器中实际用鼠标点击目录“收集本地资源”后定位到第 3/7 页，点击书签“代码示例”后定位到第 5/7 页。

普通导出与独立网络命名空间中的断网生成命令均已成功：

```sh
.tmp/venv/bin/doc-forge pdf examples/pdf_export/长文示例.md -o .tmp/artifacts/中文长文.pdf
TMPDIR="$PWD/.tmp" XDG_CACHE_HOME="$PWD/.tmp/cache" unshare -n .tmp/venv/bin/doc-forge pdf examples/pdf_export/长文示例.md -o .tmp/artifacts/中文长文-断网.pdf
```
