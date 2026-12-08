# Doc Forge

Doc Forge 是一套本地运行的文档工具。它可以构建可搜索的离线手册、从 OpenAPI 3.0 或 3.1 文件生成接口文档、导出离线 HTML 幻灯片，也可以用一份 Markdown 模板和一张 CSV 名单批量生成个性化文档。生成过程不需要模型服务，离线页面使用本地资源，不依赖在线 CDN。

## 功能亮点

- 用 `{{字段名}}` 将 CSV 列填入 Markdown 模板，预览指定行后可批量生成独立 Markdown、离线 HTML 和可点击索引。
- 构建可搜索的离线 Markdown 手册，支持本地全文搜索、目录导航和 ZIP 下载。
- 从 OpenAPI 文档生成接口手册，或将 Markdown 讲稿导出为离线幻灯片。
- 提供 EPUB、PDF、版本差异和 Git 发布说明等文档工作流。

## 安装与快速开始

安装 [uv](https://docs.astral.sh/uv/)，然后在仓库中安装项目和测试依赖：

```sh
uv sync --extra test
uv run doc-forge build examples/handbook --out dist/handbook --serve
```

命令会构建手册、启动本机服务并打开浏览器。按 Ctrl-C 停止服务。也可以不使用 `--serve`，然后直接打开 `dist/handbook/index.html`。

## 用 CSV 批量生成个性化文档

示例目录包含一份原创活动邀请模板和十位参与者名单。先预览第一行，再生成每位参与者的 Markdown 和离线 HTML：

```sh
uv run doc-forge merge examples/template_merge/invitation.md \
  --csv examples/template_merge/participants.csv \
  --out dist/invitations --name-field 姓名 --preview 1
uv run doc-forge merge examples/template_merge/invitation.md \
  --csv examples/template_merge/participants.csv \
  --out dist/invitations --name-field 姓名
```

模板中的 `{{姓名}}`、`{{活动日期}}` 等占位符会按列名替换。命令读取 UTF-8 CSV，支持带引号的字段和字段内换行；字段值按普通文本写入文档，不会被解释为模板代码。`--preview 1` 中的序号从第一条数据记录开始计数，预览会同时显示它在 CSV 中的行号。生成前会报告模板缺少的字段、空值和重名文件，并标出对应行号；已存在的目标文件不会被覆盖。

输出目录包含每人的 `.md`、`.html` 文件和可点击的 `index.html` 索引，页面资源内嵌，可断网打开。源模板和 CSV 保持原样。运行 `uv run doc-forge merge --help` 查看命令参数；完整示例（包含带引号、多行及特殊字符的字段）见 [`examples/template_merge`](examples/template_merge)。

## 从 Markdown 生成离线幻灯片

用单独一行的 `---` 分隔幻灯片；每页可以写标题、列表、代码块、普通表格和本地图片：

````markdown
# 服务架构

这一页介绍请求流向。

---

## 处理流程

- 接收请求
- 验证输入
- 返回结果

---

## 示例代码

```python
def greet(name):
    return f"你好，{name}！"
```
````

一条命令生成可直接离线打开的演示文件夹：

```sh
uv run doc-forge slides examples/slides_export/talk.md --out dist/slides
```

打开 `dist/slides/index.html` 即可播放。图片相对讲稿路径解析，并随演示一同复制。播放器提供中文目录、当前页码、键盘翻页和打印；打印时会逐页输出并隐藏播放控件。完整示例讲稿和图片见 [`examples/slides_export`](examples/slides_export)。

CLI 入口通过 `slides_export.export_slides` 保留导出接口，实际页面渲染及播放器资源由 `slide_decks.build_slides` 统一提供。样式和脚本随 Python 包一同打包。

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
uv run python scripts/smoke-api-reference.py
uv run python scripts/smoke-epub-export.py
uv build
```

运行 `python scripts/create_release_notes_demo.py` 可在临时目录创建带有两个标签和多类中文提交的 Git 示例仓库。
