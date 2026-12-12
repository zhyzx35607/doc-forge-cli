# Doc Forge 文档工坊

Doc Forge 是一组在本机运行的 Markdown 文档工具。它可以将 Markdown 文件夹构建为可搜索的离线手册、带章节导航的离线文档站或 EPUB 电子书，从 OpenAPI 3.0 或 3.1 文件生成接口手册，把讲稿导出为离线 HTML 幻灯片，将单篇 Markdown 转为可编辑的 Word 文档或带目录书签的中文 PDF，也能将任务清单制作为可勾选并记住进度的操作手册，并把 Markdown 表格批量导出为 CSV。

- **离线演示：** 用 `---` 分页，键盘翻页、目录跳转、查看讲者备注、切换明暗主题并放大图片，浏览器按每页一张打印为 PDF。
- **离线阅读：** 用 `doc-forge site build` 将 Markdown 文件夹生成带文件树、页内标题导航和中文全文搜索的阅读站，直接打开首页即可使用。
- **文档交付：** 从 Markdown 文件夹构建可搜索手册或带前后篇导航的离线文档站，打包本地资源，导出 HTML、PDF 和 EPUB，也可将单篇 Markdown 转为可编辑的 Word 文档或排版为带目录和书签的 PDF。
- **内容整理：** 从 OpenAPI 生成接口手册，用 CSV 与模板批量生成文档，将 Markdown 表格导出为 CSV，比较手册版本并起草发布说明。
- **链接检查：** 用 `doc-forge link-audit` 扫描 Markdown 文件夹中的相对文件链接和网页链接，列出失效目标及其源文件行号，并可导出简体中文 Markdown 报告。

## 安装与快速开始

需要 Python 3.11 或更新版本。在仓库根目录安装：

```sh
python3 -m pip install .
doc-forge site build examples/reading_site --out dist/reading-site
doc-forge docx examples/docx_export/示例.md -o dist/项目交接说明.docx
table-export examples/table_export/documents/交付计划.md -o dist/tables
doc-forge slides examples/slides_export/talk.md -o dist/offline-talk
doc-forge 电子书 examples/epub_export/book --output dist/山海之间的离线手册.epub
doc-forge site-export examples/site_export --out dist/site-export
doc-forge html-site examples/site_export --out dist/阅读站点
# PDF 需先按下方说明安装系统渲染库和中文字体
doc-forge pdf examples/pdf_export/长文示例.md -o dist/长文示例.pdf
```

打开 `dist/reading-site/index.html`，即可离线浏览多篇中文资料、查看目录和搜索关键词。阅读站无需部署服务，也无需安装前端构建工具；分享时复制整个 `dist/reading-site/` 目录。

安装项目时会同时安装 Markdown 解析器和 DOCX 生成所需的 `python-docx`。导出 DOCX 不需要另外安装 Word、LibreOffice 或系统排版库。

导出 PDF 除 Python 包外还需要系统提供 Pango、Fontconfig 等 WeasyPrint 渲染库，以及支持简体中文的字体；安装方法见下方 PDF 导出章节。

双击 `dist/offline-talk/index.html`，即可在浏览器中演示包含中文代码、图片与讲者备注的 7 页讲稿。页面通过 `file://` 直接打开，断网仍可播放。把整个 `dist/offline-talk/` 目录复制到另一台电脑即可交付。

也可以使用 [uv](https://docs.astral.sh/uv/) 安装和运行：

```sh
uv sync
uv run doc-forge site build examples/reading_site --out dist/reading-site
uv run doc-forge docx examples/docx_export/示例.md -o dist/项目交接说明.docx
uv run table-export examples/table_export/documents/交付计划.md -o dist/tables
uv run doc-forge slides examples/slides_export/talk.md -o dist/offline-talk
uv run doc-forge 电子书 examples/epub_export/book --output dist/山海之间的离线手册.epub
uv run doc-forge pdf examples/pdf_export/长文示例.md -o dist/长文示例.pdf
uv run doc-forge html-site examples/site_export --out dist/阅读站点
```

查看所有命令用 `doc-forge --help`；构建并预览现有手册示例用：

```sh
doc-forge build examples/handbook --out dist/handbook --serve
```

`--serve` 会启动本机服务并打开浏览器，按 Ctrl-C 停止。下面的 `uv run doc-forge` 命令也可以直接改为已安装的 `doc-forge`。

## 检查 Markdown 文档中的失效链接

`link-audit` 会递归扫描目录中的 Markdown 文档，检查文档相对路径链接是否指向存在的文件，并默认检查网页链接。结果包含链接所在的 Markdown 文件、行号和链接目标；指定 `--report` 可同时写出简体中文 Markdown 报告：

```sh
doc-forge link-audit examples/handbook
doc-forge link-audit examples/handbook --report dist/链接检查报告.md
```

终端结果会标出相对扫描目录的文件路径、行号、链接目标和失效原因，例如：

```text
链接检查完成，发现 1 个失效链接。
指南/安装.md:12  missing.md  目标文件不存在
```

网络不可用或只需检查本地文件链接时，可用 `--skip-web` 跳过网页链接检查：

```sh
doc-forge link-audit examples/handbook --skip-web
doc-forge link-audit examples/handbook --skip-web --report dist/本地链接检查报告.md
```

链接目标按引用它的 Markdown 文件所在目录解析。运行 `doc-forge link-audit --help` 可查看完整参数。
发现失效链接时命令返回状态码 `1`，未发现时返回 `0`，可直接用于自动化检查。

## 从 Markdown 生成离线幻灯片

用独占一行的 `---` 分页。每页可写标题、列表、表格、代码块和图片；代码围栏里的 `---` 只是代码，不会分页。讲者备注写在 `<!-- notes: ... -->` 注释中，内容仍可使用 Markdown：

~~~markdown
## 方案

- 所有资源都放在本机

<!-- notes:
讲者提示：这里补充给演讲者的背景，不显示给观众。
-->

---

## 下一页
~~~

在仓库中运行 `uv sync` 安装后，执行一条命令即可生成自带网页、样式、脚本和图片的演示目录：

```sh
uv run doc-forge slides examples/slides_export/talk.md -o dist/offline-talk
```

需要指定演示标题时添加 `--title "社区资料离线演示"`，也可以先查看完整参数：

```sh
uv run doc-forge slides --help
```

双击 `dist/offline-talk/index.html` 即可播放。分享时复制整个输出目录，其中的 `_docforge/` 保存本地样式和脚本，`assets/` 保存讲稿引用的图片。

- 用方向键、空格或 PageUp / PageDown 翻页，Home / End 跳到首尾页。
- 在控制栏输入页码并按回车跳转，点击“目录”或按 `T` 选页。翻页时地址会更新为 `#slide-页码`，刷新后定位到该页，例如 `#slide-3` 对应第 3 页。删除地址末尾的页码片段后打开，回到第 1 页。
- 讲者备注默认隐藏，点击“讲者备注”或按 `N` 查看；再次操作即可收起。
- 点击“深色主题”在明暗主题间切换；点击幻灯片里的图片可放大，按 `Esc` 关闭。
- 点击“打印 / PDF”，在浏览器打印窗口选择“另存为 PDF”。每张幻灯片对应一页横向 16:9 打印稿，操作控件和讲者备注始终隐藏。打印时关闭浏览器页眉页脚，保留网页定义的页面尺寸。

图片请使用相对讲稿的本地路径通过 Markdown 语法引用；也可以使用 `../assets/图.png` 等共享本地资源路径，生成时会复制到输出目录。导出的页面会阻止原始 HTML 中的联网资源；请将需要的图片等素材放在本地。为确保打印时每页内容完整，请控制单页文字、代码和图片的数量。完整原创讲稿、代码、SVG 图示与离线演示步骤见 [`examples/slides_export/README.md`](examples/slides_export/README.md)。

按下方“开发与验证”安装测试依赖和 Chromium 后，可用已安装的真实 CLI 生成示例，并在断网浏览器中验证翻页、页码跳转、备注切换和图片加载。脚本还会生成 PDF，检查每页分页、中文、代码、图示及备注隐藏效果：

```sh
uv run python scripts/smoke-slides.py --out .tmp/slides-smoke
```

## 用 CSV 和模板批量生成文档

准备一份 UTF-8 CSV 名单和一份 Markdown 模板，在模板中用 `{{字段名}}` 标出需要替换的位置。下面的示例是一份社区阅读交换会邀请函，包含十位虚构参加者：

```sh
uv run doc-forge merge examples/template_merge/invitation.md \
  examples/template_merge/attendees.csv \
  --out dist/invitations --name-field 姓名
```

生成前会检查模板引用的字段是否都在 CSV 表头中，以及文件名是否重复。有问题时会列出字段或对应的 CSV 行号并停止生成。可以先预览 CSV 中某条记录，表头是第 1 行，记录按它在 CSV 文件中开始的物理行定位，多行单元格会占用后续行号：

```sh
uv run doc-forge merge --help
uv run doc-forge merge examples/template_merge/invitation.md \
  examples/template_merge/attendees.csv --name-field 姓名 --preview 2
```

批量生成后，输出目录中每位参加者各有一份 Markdown 和可离线打开的 HTML，并附有 `index.html` 索引页。直接打开 `dist/invitations/index.html`，点击姓名即可阅读文档。同一命令再次生成会更新同名文档和索引，输出路径命中模板或源 CSV 时会停止。

CSV 支持中文、带引号字段和多行单元格。字段中的 `&`、`<东门>`、`*星号*` 和字面值 `{{姓名}}` 都会按普通文本显示，不会执行 HTML、Markdown 或再次替换占位符。多行内容会在 HTML 中换行显示。完整原创模板、十人名单以及缺少字段、重复姓名的错误输入见 [`examples/template_merge`](examples/template_merge)。

## 将 Markdown 表格批量导出为 CSV

`table-export` 可从单篇 Markdown 文档或目录中提取表格，并将每张表格写入独立 CSV 文件。传入目录时会递归处理其中的 Markdown 文档。默认导出所有表格；使用 `--table` 可按表格所属标题或从 1 开始的序号筛选，也可重复指定该选项来选择多张表格：

```sh
uv run table-export examples/table_export/documents/交付计划.md -o dist/tables
uv run table-export examples/table_export/documents/交付计划.md --table "验收步骤" -o dist/selected-table
uv run table-export examples/table_export/documents/交付计划.md --table 1 -o dist/first-table
uv run table-export examples/table_export/documents -o dist/example-tables
```

`-o`、`--out` 或 `--output` 均可指定输出目录，不存在时会自动创建。按标题筛选时会导出标题相同的所有表格；按数字筛选时，序号从每篇文档的第一张表格开始计算。CSV 保留表头、空单元格、中文和单元格内换行；行内代码的格式标记会去掉，代码文本保留。含逗号或双引号的内容按 CSV 规则引用和转义，可用常见表格软件或 CSV 解析器读取。

文件名由源 Markdown 文件名和表格标题组成，例如 `交付计划-发布清单.csv`。同一文档中标题重复时，后续文件依次加上 `-2`、`-3` 等序号；没有可用标题时使用 `表格-1`、`表格-2` 等文档内序号。批量处理多个源文件时会在文件名前加入相对路径，以避免同名表格互相覆盖。可使用独立的 `table-export` 命令，也可通过 `doc-forge table-export` 调用；运行 `uv run table-export --help` 查看参数。含重复标题、空单元格、代码、中文逗号和引号的示例见 [`examples/table_export`](examples/table_export)。

可以直接用示例目录执行一次批量导出，再用 Python 标准库的 CSV 解析器回读中文内容：

```sh
rm -rf .tmp/table-export
uv run table-export examples/table_export/documents --out .tmp/table-export
python3 - <<'PY'
import csv
from pathlib import Path

output = Path(".tmp/table-export")
for path in sorted(output.glob("*.csv")):
    with path.open(encoding="utf-8", newline="") as csv_file:
        rows = list(csv.reader(csv_file))
    print(path.name, len(rows), "行", len(rows[0]) if rows else 0, "列", rows[1:] and rows[1][0])
PY
```

示例会生成 `交付计划-发布清单.csv`、`交付计划-发布清单-2.csv`、`交付计划-验收步骤.csv`、`地区调研-表格-1.csv` 和 `地区调研-发布清单.csv`。输出文件可直接交给电子表格软件打开。

## 一条命令生成可搜索的离线阅读站

将项目资料按目录放好，运行：

```sh
doc-forge site build examples/reading_site --out dist/reading-site
```

直接用浏览器打开 `dist/reading-site/index.html`，不需要启动本机服务器。页面提供文件树、当前文档的标题目录和中文全文搜索；搜索结果附带正文片段，点击即可阅读对应内容。所有页面、搜索数据、样式和脚本都在本地，通过 `file://` 打开也能搜索和跳转；手机或窄窗口也可收起导航后阅读。

源目录可以保留现有层级，例如：

```text
资料库/
├── index.md
├── 指南/
│   ├── 开始阅读.md
│   └── 维护/
│       └── 更新资料.md
├── 参考/
│   └── 常见问题.md
└── assets/
    └── 资料流转.svg
```

文档间使用相对链接，例如 `[更新资料](维护/更新资料.md#更新资料)`；图片路径相对于当前 Markdown 文件，例如 `![资料流转图](../assets/资料流转.svg)`。生成时会转换文档链接并复制本地图片，保留代码块和标题层级。需要离线显示的图片应先保存在文档目录中。

`--out`（也可写作 `-o` 或 `--output`）指定输出目录；用 `--title "项目资料库"` 设置站点名称。完整参数见 `doc-forge site build --help`。原有的 `doc-forge site 源目录 --out 输出目录` 写法仍可使用。

仓库的 [`examples/reading_site`](examples/reading_site) 包含多级中文文档、跨文档标题链接、代码和本地图片。构建后断开网络，再打开首页，搜索“离线交接”，点击结果并阅读正文；随后沿“开始阅读 → 更新资料 → 常见问题”的链接阅读，点击页内标题目录，并确认资料流转图正常显示。

交给同事时，将整个 `dist/reading-site/` 目录打包或复制到移动存储设备，接收方解压后打开其中的 `index.html` 即可。请保留生成目录中的资源文件及目录层级。源 Markdown 修改后，重新运行同一条构建命令并分发更新后的整个目录；搜索索引也会随之更新。文中的外部网址仍需网络访问，要离线交付的图片请放在源目录中。

## 构建 Markdown 手册

把 Markdown 页面、图片和其他资源放在同一个文件夹中：

```sh
uv run doc-forge build ./my-handbook --out ./dist/my-handbook
```

文件夹结构会成为手册目录。相对 Markdown 链接会转换为页面链接，标题会获得稳定锚点，本地图片和资源会被复制。构建会提示失效的本地链接；生成的站点还包含本地全文搜索和 ZIP 下载。

可在源文件夹中添加 `doc-forge.toml` 设置标题、作者、版本和目录顺序：

```toml
title = "运维手册"
author = "技术团队"
version = "2.4.0"
nav_order = ["index.md", "setup/installation.md", "reference/commands.md"]
```

未设置配置时，标题取自文件夹名称，页面按路径排序。生成的链接使用相对路径，手册可以移动到不同 URL 路径下。部分浏览器也允许直接通过 `file://` 打开；需要稳定的搜索和浏览器存储功能时，建议使用 `--serve` 或其他静态文件服务。

## 导出离线 HTML 阅读站点

`html-site` 可将单篇 Markdown 文档或整个目录生成静态阅读站点。传入目录时，目录中的 Markdown 文件会各自生成 HTML 页面；传入单篇文档时，还会收录它通过相对链接引用的其他 Markdown 页面。页面侧栏提供中文目录导航，文档间链接会指向生成后的页面，并保留标题层级、代码块和标题锚点。

```sh
uv run doc-forge html-site examples/site_export --out dist/阅读站点
uv run doc-forge html-site examples/handbook/guides/first-build.md --out dist/单篇阅读
```

目录模式会复制目录内的本地图片和其他资源；单篇模式也会收录关联页面引用的本地资源。有根目录 `index.md` 时它会作为首页；否则会优先使用根目录 `README.md`，再选择按路径排序的首篇文档。导出后无需启动服务，直接在浏览器打开输出目录中的 `index.html` 即可离线阅读。原有外部链接仍指向其网络地址；分享或部署时复制整个输出目录。输入文件或目录通过位置参数指定，输出目录用必需的 `--out` 指定；完整帮助可运行 `uv run doc-forge html-site --help` 查看。

## 从 Markdown 文件夹生成离线文档站

`site-export` 会把多篇 Markdown 直接生成可离线浏览的小型静态站点，不需要安装网站框架。文件夹层级会成为侧栏中的章节层级；根目录的 `index.md` 作为首页，其他文档按相对路径排序，并可通过页面内导航返回首页、阅读前后篇。Markdown 之间的相对链接会指向生成页面，本地图片等资源会复制到输出目录。

```sh
uv run doc-forge site-export examples/site_export --out dist/site-export
```

源目录可以按主题和章节组织，保留图片等素材的相对路径：

```text
项目手册/
├── index.md
├── 章节/
│   ├── 01-开始.md
│   ├── 02-离线交付.md
│   └── 参考/
│       └── 资源清单.md
└── assets/
    └── 文档流程.svg
```

在 Markdown 中使用相对路径引用本地图片，例如 `![流程图](../assets/文档流程.svg)`；指向其他 Markdown 的相对链接会改为生成页面的链接。生成后可直接打开 `dist/site-export/index.html`，也可在输出目录启动静态服务：

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory dist/site-export
```

然后访问 `http://127.0.0.1:8000/`。站点只依赖生成的 HTML、样式和本地资源；移动或分享时复制整个输出目录。仓库中的 [`examples/site_export`](examples/site_export) 包含多篇中文文档、嵌套章节、页面互链和 SVG 图片，可直接用于练习导出。命令参数可通过 `uv run doc-forge site-export --help` 查看。

## 生成可勾选的离线操作清单

将一份包含 Markdown 任务清单的文件导出为带章节目录和完成进度的独立离线手册：

```sh
uv run doc-forge checklist-handbook examples/checklist_handbook/设备安装.md \
  --out dist/office-checklist --title "办公室路由器安装"
```

查看该命令的参数和进度文件说明：

```sh
uv run doc-forge checklist-handbook --help
```

直接打开 `dist/office-checklist/index.html` 即可使用，断网后仍可操作。清单支持 `- [ ] 待办任务` 和 `- [x] 已完成任务`，并保留原有代码块、本地图片。命令生成所需的本地样式、脚本及图片，不会改写原始 Markdown。示例是一份小型办公室 Wi-Fi 路由器安装与交接清单，包含设备连线图、配置检查、连通性验收和交接步骤。

每个章节会显示完成进度。可以只看未完成项、清空当前进度、导出 JSON 进度文件，或导入此前导出的文件。勾选状态保存在本机当前浏览器配置的本地存储中，并按浏览器访问来源和原始 Markdown 内容区分。同一配置、同一来源下，由内容相同的 Markdown 生成的手册会共享进度。进度不会写回 Markdown，也不会上传到账号或云端。更换浏览器配置或清除浏览数据后，可导入此前导出的 JSON 文件恢复进度。直接通过 `file://` 打开时，各浏览器对本地文件存储的处理可能不同；需要稳定保存时，请使用本机静态文件服务，并从同一地址打开手册。页面若提示无法保存，请先导出进度再关闭。

浏览器限制 `file://` 本地存储时，可在手册目录启动只监听本机的静态服务，无需外网连接。

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory dist/office-checklist
```

然后打开 `http://127.0.0.1:8000/`。后续继续使用相同地址和端口打开手册，即可读取同一浏览器配置中的进度。

交接时，将整个手册目录和导出的 JSON 文件一同携带，到目标设备打开手册后点击“导入进度”。进度文件按原始 Markdown 内容校验，只能导入由同一份未修改清单生成的手册。修改清单内容后，请重新生成手册并从新版本开始记录。

打印视图会保留当前勾选状态，并隐藏屏幕操作控件，便于现场携带纸质清单。示例和本地图片见 [`examples/checklist_handbook`](examples/checklist_handbook)。

在已安装 Playwright Chromium 的开发环境中，可以运行示例自带的真实浏览器冒烟检查。脚本会调用已安装的 `doc-forge` 命令生成这份清单，在本地离线浏览器中检查勾选、刷新、导入导出、打印和源文件未被改写：

```sh
uv run python examples/checklist_handbook/smoke.py
```

## 生成离线 OpenAPI 接口手册

提供 OpenAPI 3.0 或 3.1 的本地 JSON、YAML 文件，直接生成浏览器可打开的静态手册：

```sh
uv run doc-forge openapi-docs examples/openapi_handbook/openapi.yaml --out dist/api-handbook
```

打开 `dist/api-handbook/index.html` 即可使用。手册按标签组织接口，支持按路径和摘要搜索、接口锚点跳转，并展示参数必填状态、请求体、响应状态码、结构和示例。每个接口都提供可复制的 curl 示例。页面、样式和脚本均为本地文件，浏览器可断网使用；生成和浏览过程不会调用真实接口，凭据使用占位符。

生成器支持当前文件内的 JSON Pointer `$ref`。所有跨文件引用（包括相对路径文件和 URL）都会列入报告并保留为未解析标记，不会读取或下载。复杂结构的展示范围也有限，`allOf`、`oneOf`、`anyOf`、`not`、`$dynamicRef`、`callbacks`、`webhooks`、参数序列化细节、响应头和 links 不会完整展开。示例规范、离线构建和浏览器冒烟脚本见 [OpenAPI 手册示例](examples/openapi_handbook/README.md)。

如果需要先编辑生成内容，也可以运行 `doc-forge openapi` 输出 Markdown 文件，再使用 `doc-forge build` 构建常规手册：

```sh
uv run doc-forge openapi examples/openapi_handbook/openapi.yaml --out dist/api-handbook-source
uv run doc-forge build dist/api-handbook-source --out dist/api-handbook
```

## 向现有手册添加 API 参考

从本地 OpenAPI 3.x JSON 或 YAML 文件生成端点页面：

```sh
uv run doc-forge api-reference examples/api-reference/openapi.yaml \
  --handbook examples/handbook --base-url https://api.example.test/v1
uv run doc-forge build examples/handbook --out dist/handbook
```

页面会写入手册的 `api-reference/` 目录，并在下一次构建时加入导航。每个端点包含已文档化的参数、请求与响应详情、示例、关联架构和可复制的 curl 命令。基础 URL 只会改变显示的命令，工具不会发起 API 请求或添加凭据。重复运行会刷新生成的区域，不会改动手写页面。示例规格见 [`examples/api-reference/openapi.yaml`](examples/api-reference/openapi.yaml)。

## 阅读标注

构建手册时添加浏览器本地的书签和个人笔记面板：

```sh
uv run doc-forge build ./my-handbook --out ./dist/my-handbook --reader-notes --serve
```

读者可以为页面或标题加书签、附加笔记，并通过 JSON 导入导出，或导出为带手册链接的 Markdown。标注存放在当前浏览器的本地存储中，不需要账户或后端。不同地址（包括本机服务端口）对应不同存储空间；请使用同一地址重新打开手册，或通过导出文件转移标注。

## 比较构建版本

比较两个已生成的手册，并可将报告保存为 Markdown：

```sh
uv run doc-forge diff ./dist/handbook-v1 ./dist/handbook-v2
uv run doc-forge diff ./dist/handbook-v1 ./dist/handbook-v2 \
  --format markdown --out handbook-diff.md
```

报告列出新增、删除、重命名和内容有变化的页面，并附上简短文本片段。

## 从 Git 提交生成发布说明

在手册的 Git 仓库中，根据两个本地 Git 引用生成可编辑的发布草稿：

```sh
uv run doc-forge release-notes --from v2.3.0 --to v2.4.0 --source ./handbook \
  --highlight "搜索速度更快" --hide-housekeeping
```

工具会按功能、修复和不兼容变更整理常规提交，并把其他提交保留在待审阅区域。可添加人工撰写的亮点，并隐藏维护性提交。草稿写入 `handbook/releases/`，同时更新关联的索引页；使用常规手册构建命令即可发布。

## 将 Markdown 长文导出为 PDF

`doc-forge pdf 输入文件 -o 输出文件` 将单篇 Markdown 排版为可打印、可离线阅读的 PDF，保留本地图片、表格和代码块。文首目录包含可点击的章节名和页码，PDF 书签按标题层级排列；长代码行自动换行，长表格按行跨页并重复表头。

PDF 使用 WeasyPrint 排版。除 `python3 -m pip install .` 或 `uv sync` 安装的 Python 依赖外，还需要系统渲染库和中文字体。Ubuntu 或 Debian 可安装：

```sh
sudo apt update
sudo apt install fonts-noto-cjk fontconfig libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0
```

macOS 可使用 Homebrew：

```sh
brew install pango fontconfig
brew install --cask font-noto-sans-cjk-sc
```

Windows 请先按 [WeasyPrint 安装文档](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#installation) 配置系统库，再运行命令。安装后可用 `fc-list :lang=zh family` 查看 Fontconfig 识别到的中文字体；缺少常见中文字体时，命令会提示安装字体或使用 `--font`。

依赖准备好后，运行以下命令生成原创中文长文示例：

```sh
doc-forge pdf examples/pdf_export/长文示例.md \
  -o dist/离线文档交付指南.pdf --title "离线文档交付指南" \
  --page-size A4 --margin 20mm
```

标题默认取首个一级标题或文件名。纸张支持 A3、A4、A5、Letter 和 Legal，横向可写 `--page-size 'A4 landscape'`。页边距支持一至四个非负 CSS 长度值；两个值依次为上下、左右，四个值按上、右、下、左排列，例如 `--margin '15mm 20mm'` 或 `--margin '15mm 18mm 20mm 18mm'`。

也可指定本地中文字体文件，支持 TTF、OTF、TTC 和 OTC。字体须包含文档使用的中文字形，生成后会嵌入 PDF，阅读时无需再安装同款字体：

```sh
doc-forge pdf examples/pdf_export/长文示例.md \
  -o dist/长文示例.pdf --font ./fonts/NotoSansCJKsc-Regular.otf
```

相对图片路径以 Markdown 文件所在目录为准，路径中的中文和空格可保留；远程图片会报错，请先下载为本地图片再引用。安装依赖、备齐字体与图片后，可断网直接运行已安装的 `doc-forge` 命令再次生成。PDF 阅读不需要网络，文档中的外部链接仍指向原网址。

运行 `doc-forge pdf --help` 可查看完整中文帮助。使用 Poppler 提供的 `pdfinfo`、`pdftotext`、`pdffonts` 检查页数、中文文本及字体嵌入情况（Ubuntu、Debian 可安装 `poppler-utils`，macOS 可安装 `poppler`）：

```sh
pdfinfo dist/离线文档交付指南.pdf
pdftotext dist/离线文档交付指南.pdf - | head -n 40
pdffonts dist/离线文档交付指南.pdf
```

再用 PDF 阅读器打开文件，点击目录与书签确认章节定位，查看本地图片、跨页表头和长代码末尾。示例源文与复核步骤见 [`examples/pdf_export/README.md`](examples/pdf_export/README.md)。

## 将 Markdown 导出为可编辑的 Word 文档

将一篇 UTF-8 Markdown 文档直接交付为 DOCX：

```sh
doc-forge docx examples/docx_export/示例.md -o dist/项目交接说明.docx
```

用 Word、LibreOffice 或兼容办公软件打开生成文件，即可继续修改正文、列表、代码和表格。导出会保留标题层级、段落、有序与无序列表、粗体、斜体、行内代码、代码块、表格、可点击链接和本地图片，并设置中文字体、页眉和页码。图片嵌入 DOCX，交付时只需发送生成的文件。

| 参数 | 用途 |
| --- | --- |
| `-o 路径`、`--out 路径`、`--output 路径` | 必填，指定 `.docx` 输出文件，自动创建上级目录 |
| `--title "项目交接说明"` | 设置文档属性与默认页眉的标题；默认取首个一级标题或源文件名，正文标题仍以 Markdown 为准 |
| `--toc` | 在正文前插入可跳转的目录，后续可在办公软件中更新 |
| `--header "文档维护组"` | 自定义页眉文字，默认使用文档标题 |

例如，需要目录和自定义页眉时：

```sh
doc-forge docx examples/docx_export/示例.md \
  -o dist/项目交接说明.docx --title "项目交接说明" \
  --toc --header "文档维护组"
```

图片路径相对于 Markdown 文件所在目录解析，推荐使用 PNG 或 JPEG。路径包含空格时可写为 `![交付流程](<assets/交付 流程.png>)`。远程图片需先下载到本地；SVG 图片需先转为 PNG 或 JPEG。导出过程在本机完成，无需联网。

生成后检查标题导航、表格、代码和图片；使用 `--toc` 时，可在办公软件中“更新目录”以刷新页码。完整参数见 `doc-forge docx --help`，中文图文示例及复核步骤见 [`examples/docx_export/README.md`](examples/docx_export/README.md)。

## 发布 HTML、PDF 和 EPUB

`publish` 可以一次生成搜索式 HTML 手册、PDF、EPUB 或全部格式：

```sh
uv run doc-forge publish examples/handbook --format html --out dist/handbook
uv run doc-forge publish examples/handbook --format pdf --out dist/print --page-size A4
uv run doc-forge publish examples/handbook --format epub --out dist/reader
uv run doc-forge publish examples/handbook --format all --out dist/publication
```

使用 `--title`、`--author` 和 `--cover` 设置发布信息及本地封面图片。PDF 页面尺寸可通过 `--page-size` 选择，例如 `A4` 或 `Letter`。工具会优先使用源文件夹 `doc-forge.toml` 中的标题、作者、版本和目录顺序。安装依赖后，生成过程不需要在线服务。

## 将 Markdown 文档导出为 EPUB 电子书

`电子书` 可把单篇 Markdown、按顺序列出的多篇 Markdown，或含有多篇文档的文件夹制作成 EPUB 3；英文命令 `epub` 也可使用。推荐把书稿放在一个目录中，并在 `doc-forge.toml` 里设置章节顺序。仓库的原创示例包含中文正文、多级标题、代码块、列表、书内链接和本地图片：

```sh
uv run doc-forge 电子书 examples/epub_export/book \
  --output dist/山海之间的离线手册.epub
```

只导出一篇文档时，直接传入文件路径；该文档引用的本地图片也会打包：

```sh
doc-forge 电子书 examples/epub_export/book/chapters/prepare.md \
  -o dist/出发前整理资料.epub
```

也可以直接把多个文件按成书顺序传入命令：

```sh
uv run doc-forge 电子书 \
  examples/epub_export/book/index.md \
  examples/epub_export/book/chapters/prepare.md \
  examples/epub_export/book/chapters/read-offline.md \
  --title "山海之间的离线手册" --author "文档工坊示例组" \
  -o dist/山海之间的离线手册.epub
```

目录模式会按 `doc-forge.toml` 中的 `nav_order` 排列章节；未列出的文档按路径接在后面。多文件模式则按命令行中的文件顺序排列。`--title` 和 `--author` 可设置书名与作者，`--output`、`--out` 或 `-o` 用于指定 `.epub` 输出路径，缺少的上级目录会自动创建。目录模式的输出文件须放在书稿目录之外，例如上面的 `dist/`。单篇模式省略书名时使用首个一级标题，并从 Markdown 文件所在目录的配置读取作者。

标题层级会出现在阅读器目录中，章节正文保留代码块、列表和链接。相对图片随书打包，书内链接指向已收录的章节与标题；单篇或多文件模式只收录传入的文档，若正文链接到其他 Markdown 页面，请将这些页面一并传入。外部链接保持原网址。生成的 EPUB 可用 Apple Books、Thorium Reader 或 Calibre 打开，也可导入手机和平板阅读器。运行 `doc-forge 电子书 --help` 可查看完整中文帮助。

中文示例的目录结构、配置方法及核验步骤见 [`examples/epub_export/README.md`](examples/epub_export/README.md)，示例源文件见 [`examples/epub_export/book`](examples/epub_export/book)，真实命令生成与 EPUB 结构检查脚本见 [`scripts/smoke-epub-export.py`](scripts/smoke-epub-export.py)。

## 开发与验证

安装测试依赖和 Chromium 后运行项目检查：

```sh
uv sync --extra test
export PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST="https://npmmirror.com/mirrors/playwright"
export PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT=180000
uv run playwright install chromium
uv run pytest
uv run python scripts/browser_smoke.py --source examples/handbook --reader-notes
uv run python scripts/smoke-template-merge.py
uv run python scripts/smoke-api-reference.py
uv run python scripts/smoke-epub-export.py
uv run python scripts/smoke-slides.py
uv run python examples/checklist_handbook/smoke.py
uv build
```

运行 `python scripts/create_release_notes_demo.py` 可在临时目录创建带有两个标签和多类中文提交的 Git 示例仓库。
