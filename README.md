# Doc Forge

Doc Forge 是一组在本机运行的 Markdown 文档工具。它可以将 Markdown 文件夹构建为可搜索的离线手册，从 OpenAPI 3.0 或 3.1 文件生成接口手册，把讲稿导出为离线 HTML 幻灯片，或将任务清单制作为可勾选并记住进度的操作手册。

使用 CSV 名单和 Markdown 模板，还能批量生成个性化通知、回执和邀请函。生成结果带有本地资源，不依赖在线 CDN，也不需要模型服务。

## 安装与快速开始

需要 Python 3.11 或更新版本。安装 [uv](https://docs.astral.sh/uv/)，然后在仓库中安装项目：

```sh
uv sync
uv run doc-forge build examples/handbook --out dist/handbook --serve
```

命令会构建手册、启动本机服务并打开浏览器。按 Ctrl-C 停止服务。也可以不使用 `--serve`，然后直接打开 `dist/handbook/index.html`。

也可以用 `python3 -m pip install .` 安装到当前 Python 环境，安装后直接运行 `doc-forge`。例如，一条命令生成可离线演示的幻灯片：

```sh
doc-forge slides examples/slides/讲稿.md --out dist/slides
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

CSV 支持中文、带引号字段和多行单元格。字段中的 `&`、`<东门>`、`*星号*` 和字面值 `{{姓名}}` 都会按普通文本显示，不会执行 HTML、Markdown 或再次替换占位符。多行内容会在 HTML 中换行显示。下面展示完整原创邀请函和十人名单，仓库中的 UTF-8 文件见 [`examples/template_merge`](examples/template_merge)。

邀请函模板使用 `{{字段名}}` 引用名单列：

~~~markdown
# {{活动名称}}｜邀请函

**邀请对象：** {{姓名}}

**日期：** {{日期}} · {{时间}}

**地点：** {{地点}}

## 邀请

{{姓名}}，你好！

我们想邀请你参加这场轻松的社区阅读交换会。带来一本愿意分享的书，也可以只带好奇心来逛逛。现场会有交换书架、短篇朗读和自由交流时间。

## 给你的提醒

{{备注}}

期待在书页之间与你相见！

社区阅读小组
~~~

名单中每一行对应一位参加者，特殊字符、引号、字面占位符和多行备注也有示例：

~~~csv
姓名,活动名称,日期,时间,地点,备注
林溪,春日纸上漫游,2027年5月22日,14:00—16:30,云杉社区活动室（二层）,欢迎带一本适合交换的书。
周屿,春日纸上漫游,2027年5月22日,14:00—16:30,云杉社区活动室（二层）,现场提供书签和便签纸。
陈星,春日纸上漫游,2027年5月22日,14:00—16:30,云杉社区活动室（二层）,如有喜欢的短篇，也欢迎带来朗读。
许岚,春日纸上漫游,2027年5月22日,14:00—16:30,云杉社区活动室（二层）,"带上你喜欢的“书”与 & 标记；展板位置在 <东门>。字面内容 {{姓名}} 和 *星号* 会原样显示；主持人说：""欢迎来玩！"""
顾禾,春日纸上漫游,2027年5月22日,14:00—16:30,云杉社区活动室（二层）,我们会准备无咖啡因的热茶。
沈知,春日纸上漫游,2027年5月22日,14:00—16:30,云杉社区活动室（二层）,请在入口处领取手写名牌。
叶明,春日纸上漫游,2027年5月22日,14:00—16:30,云杉社区活动室（二层）,可以把想交换的书提前贴上小纸条。
唐晓,春日纸上漫游,2027年5月22日,14:00—16:30,云杉社区活动室（二层）,活动中途可随时进出，不必担心迟到。
苏乔,春日纸上漫游,2027年5月22日,14:00—16:30,云杉社区活动室（二层）,"""朗读环节""完全自愿，也可以安静地听。"
白川,春日纸上漫游,2027年5月22日,14:00—16:30,云杉社区活动室（二层）,"入口在社区花园旁。
到场后请看蓝色指示牌。"
~~~

在批量生成前，CLI 会检查模板字段和生成文件名。下面两个错误名单是可直接运行的检查示例，失败时不会创建输出目录。

```sh
uv run doc-forge merge examples/template_merge/invitation.md \
  examples/template_merge/缺少备注.csv \
  --out /tmp/邀请函缺字段 --name-field 姓名
```

```text
模板使用了 CSV 表头中不存在的字段：
  - 备注：模板第 17 行
请修正模板或 CSV 后重新生成。
```

```sh
uv run doc-forge merge examples/template_merge/invitation.md \
  examples/template_merge/重复姓名.csv \
  --out /tmp/邀请函重名 --name-field 姓名
```

```text
以下文件名重复，请检查对应 CSV 行：
  - doc-林溪：第 2、3 行
请修正模板或 CSV 后重新生成。
```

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
uv run doc-forge slides examples/slides/讲稿.md --out dist/slides
```

需要指定演示标题时添加 `--title "社区资料离线演示"`，也可以先查看完整参数：

```sh
uv run doc-forge slides --help
```

打开 `dist/slides/index.html` 即可播放，也可以把整个 `dist/slides` 目录复制到另一台电脑离线演示。

- 用方向键、空格或 PageUp / PageDown 翻页，Home / End 跳到首尾页。
- 在控制栏输入页码并按回车跳转；点击“目录”或按 `T` 选页，地址中的 `#slide-3` 可直接定位第 3 页。
- 讲者备注默认隐藏，点击“讲者备注”或按 `N` 查看；再次操作即可收起。
- 点击“打印 / PDF”，在浏览器打印窗口选择“另存为 PDF”。每张幻灯片对应一页横向打印稿，操作控件和讲者备注始终隐藏。

图片请使用讲稿所在目录内的相对路径 Markdown 语法引用；生成时会将图片复制到输出目录。导出的页面会阻止原始 HTML 中的联网资源；请将需要的图片等素材放在本地。为确保打印时每页内容完整，请控制单页文字、代码和图片的数量。完整原创讲稿、代码、SVG 图示与离线演示步骤见 [`examples/slides/README.md`](examples/slides/README.md)。

按下方“开发与验证”安装测试依赖和 Chromium 后，可用已安装的真实 CLI 生成示例，并在断网浏览器中验证翻页、页码跳转、备注切换和图片加载。脚本还会生成 PDF，检查每页分页、中文、代码、图示及备注隐藏效果：

```sh
uv run python scripts/smoke-slides.py --out .tmp/slides-smoke
```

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

## 发布 HTML、PDF 和 EPUB

`publish` 可以一次生成搜索式 HTML 手册、PDF、EPUB 或全部格式：

```sh
uv run doc-forge publish examples/handbook --format html --out dist/handbook
uv run doc-forge publish examples/handbook --format pdf --out dist/print --page-size A4
uv run doc-forge publish examples/handbook --format epub --out dist/reader
uv run doc-forge publish examples/handbook --format all --out dist/publication
```

使用 `--title`、`--author` 和 `--cover` 设置发布信息及本地封面图片。PDF 页面尺寸可通过 `--page-size` 选择，例如 `A4` 或 `Letter`。工具会优先使用源文件夹 `doc-forge.toml` 中的标题、作者、版本和目录顺序。安装依赖后，生成过程不需要在线服务。

也可以用 `epub` 将手册打包成单个 EPUB 3 文件：

```sh
uv run doc-forge epub ./my-handbook --out handbook.epub \
  --title "运维手册" --author "技术团队"
```

EPUB 包含目录、章节链接、本地图片和代码块。桌面设备可用 Apple Books、Thorium Reader 或 Calibre 打开；手机和平板可从文件管理器导入阅读器。交互式嵌入会替换为提示，建议在需要交互功能时附上原始页面链接。示例和冒烟脚本见 [`examples/epub_export`](examples/epub_export) 与 [`scripts/smoke-epub-export.py`](scripts/smoke-epub-export.py)。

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
