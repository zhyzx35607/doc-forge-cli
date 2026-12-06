# Doc Forge

Doc Forge 将 Markdown 文件夹变成可搜索的静态手册、EPUB 电子书、可打印的出版物和离线演示文稿。生成的内容使用本地 HTML、样式、脚本与图片，不需要托管服务。

## 安装与快速开始

安装 [uv](https://docs.astral.sh/uv/)，然后在本仓库中运行：

```sh
uv sync
uv run doc-forge build examples/handbook --out dist/handbook --serve
```

Doc Forge 会构建手册、启动本机服务器并在浏览器中打开。按 Ctrl-C 停止服务器。若不需要启动服务器，可以省略 `--serve`，再打开 `dist/handbook/index.html`。

## 将 Markdown 讲义生成为离线幻灯片

先用熟悉的 Markdown 写讲义，以单独一行 `---` 开始新的一页，再运行这一条命令：

```sh
uv run doc-forge slides examples/slide_decks/intro.md --out dist/slides
```

打开 `dist/slides/index.html` 即可演示。生成目录包含本地主题样式、代码高亮和复制好的讲义图片；断网后仍可浏览，也可以用“打印 / PDF”在浏览器中导出幻灯片。所有输出都留在指定目录中。

`examples/slide_decks/intro.md` 是完整的四页示例，内容如下：

````markdown
# 把讲义带到任何地方

- 用熟悉的 Markdown 写讲义
- 用分隔线划分幻灯片
- 打开 HTML，就能离线演示

<!-- notes:
讲者提醒：先介绍今天的目标，再按右方向键进入代码示例。
-->

---

## 用代码讲清楚

```python
slides = ["写讲义", "生成演示", "离线分享"]
for title in slides:
    print(f"开始：{title}")
```

代码高亮随演示目录一起打包，无需在线脚本。

<!-- notes:
讲者提醒：这段代码展示了从写作到分享的三个步骤。
-->

---

## 图片也能离线

![从 Markdown 讲义到离线演示和 PDF 的流程图](assets/本地图.svg)

本地图片自动复制到输出目录，整个目录可以直接带走。

<!-- notes:
讲者提醒：断开网络后，图片依然可见；分享时请保留整个输出目录。
-->

---

## 开始你的演示

1. 按方向键或空格翻页，用目录跳转
2. 按 N 查看讲者备注，按 T 打开目录
3. 用“打印 / PDF”导出每页一张的横向 PDF

```sh
doc-forge slides examples/slide_decks/intro.md --out dist/slides
```

<!-- notes:
讲者提醒：最后邀请听众修改这份讲义，再生成自己的演示。
-->
````

把讲者备注放进独立的 HTML 注释中；`notes:` 后的 Markdown 会显示在“讲者备注”面板里，不会被当作幻灯片正文。可使用上一页、下一页和目录按钮；方向键、PageUp、PageDown、空格、Home、End 翻页，N 切换备注，T 切换目录，Esc 关闭目录。地址中的 `#slide-页码` 会记住当前页。打印时每页幻灯片单独占一张横向纸张，目录、控制按钮和讲者备注不会出现在打印稿里。

## 构建自己的手册

将 Markdown 文件、图片和其他资源放在同一个文件夹内，然后构建：

```sh
uv run doc-forge build ./my-handbook --out ./dist/my-handbook
```

目录结构会成为手册导航。相对 Markdown 链接会转换为页面链接，标题会生成稳定锚点，本地图片与其他资源会复制到输出目录。构建时会报告失效的本地链接，便于分享前修复问题；生成的静态站点包含本地全文搜索和 ZIP 下载。

可在源文件夹内添加 `doc-forge.toml` 设置标题、作者、版本和页面顺序：

```toml
title = "运维手册"
author = "运维团队"
version = "2.4.0"
nav_order = ["index.md", "setup/installation.md", "reference/commands.md"]
```

导航路径相对于源文件夹。没有列出的页面仍会按路径排列在后面。未配置时，源文件夹名称会用作标题，页面按路径排序。生成的链接均为相对链接，方便迁移站点；在允许访问本地页面资源的浏览器中，也可以直接从磁盘打开。使用 `--serve` 或静态文件服务器能获得更一致的浏览器支持。

## 生成 OpenAPI 手册

从 OpenAPI 3.0 或 3.1 规范生成可编辑的手册，再构建为可浏览的网站：

```sh
uv run doc-forge openapi examples/openapi_handbook/openapi.yaml \
  --out /tmp/trailhead-handbook --base-url https://api.example.test/v1
uv run doc-forge build /tmp/trailhead-handbook --out dist/trailhead-handbook --serve
```

生成的 Markdown 按标签整理接口，保留规范中的描述和示例，链接到本地模式定义，并附带可复制的 curl 命令。规范没有提供的示例会明确标记为自动补全。程序不会调用 API，也不会添加凭据。可以像编辑普通手册那样修改生成的 Markdown，再重新构建。外部模式定义仅会出现在生成报告中，程序不会下载或猜测其内容。请参阅 [OpenAPI 手册快速说明](examples/openapi_handbook/README.md) 和采用 CC0 许可的[示例规范](examples/openapi_handbook/openapi.yaml)。

## 向现有手册添加 OpenAPI 接口参考

```sh
uv run doc-forge api-reference examples/api-reference/openapi.yaml \
  --handbook examples/handbook --base-url https://api.example.test/v1
uv run doc-forge build examples/handbook --out dist/handbook
```

命令会在 `examples/handbook/api-reference/` 下生成接口页面，并在下次构建时加入手册导航。每个页面包含参数、请求与响应说明、示例、本地模式链接和 curl 命令。基地址只用于展示生成的命令；Doc Forge 不会调用 API，也不会添加凭据。重复运行可更新自动生成的接口章节，同时保留手册其余内容。请参阅[接口参考快速说明](examples/handbook/guides/api-reference.md)和采用 CC0 许可的[示例 API](examples/api-reference/openapi.yaml)。

## 阅读者笔记

构建 HTML 手册时可以选择添加书签和个人笔记面板：

```sh
uv run doc-forge build ./my-handbook --out ./dist/my-handbook --reader-notes --serve
```

读者可为标题添加书签，并给页面或标题附上笔记。个人标注与手册内容分开保存在当前浏览器的本地存储中，不需要账户或后端服务。同一个手册地址可以继续查看和编辑标注；若要转移到另一浏览器配置，可用面板的 JSON 导入与导出功能，也可导出带手册链接的 Markdown。浏览器的本地文件支持因环境而异；使用 `--serve` 或静态文件服务器，可获得更可靠的保存与导入体验。笔记始终留在读者自己的浏览器中。

## 比较构建结果

```sh
uv run doc-forge diff ./dist/handbook-v1 ./dist/handbook-v2
uv run doc-forge diff ./dist/handbook-v1 ./dist/handbook-v2 --format markdown > handbook-diff.md
```

报告会列出新增、删除、重命名和已修改的页面，并附上简短文本片段。Markdown 格式可以直接用于更新说明。

## 从 Git 生成中文发布说明

指定两个本地 Git 版本，Doc Forge 会读取它们之间的真实提交并生成可编辑的 Markdown 草稿。默认按“重大变更”“新增”“修复”分组，其余提交会进入“其他变更”。草稿保留原始提交标题，并为维护者留出补充面向用户说明的位置；提交说明不需要遵循固定格式。提交标题或正文中出现 `#123` 这样的议题编号时，如果能从远程地址或配置中取得仓库链接，草稿会附上议题链接。

```sh
uv run doc-forge release-notes \
  --from v2.3.0 \
  --to v2.4.0 \
  --source ./handbook \
  --output ./handbook/releases/v2.4.0.md \
  --highlight "手册搜索速度更快"
```

`--from` 是不包含在范围内的起始版本，`--to` 是包含在范围内的结束版本。`--source` 指向要发布该页面的手册，也是读取 `doc-forge.toml` 的位置；`--output` 必须是该手册目录中的 Markdown 文件。可以重复使用 `--highlight` 添加更新摘要。命令不会覆盖已经存在的草稿，维护者可以安全地重新运行命令。

生成页面后，手动检查提交分组并补充说明，再用普通构建流程发布。若输出路径位于 `releases/` 下，构建会将页面加入导航，并在有 `releases/index.md` 时显示发布历史入口：

```sh
uv run doc-forge build ./handbook --out ./dist/handbook
```

### 发布说明分组与仓库链接

默认情况下，Doc Forge 从 Git 仓库的 `origin` 地址推断提交和议题链接。也可以在手册的 `doc-forge.toml` 中明确指定仓库地址、链接模板和分组规则。`patterns` 是应用于原始提交标题的 Python 正则表达式；按需覆盖默认分组，也可以增加自定义分组。没有匹配任何规则的提交始终进入“其他变更”。

```toml
[release_notes]
repository_url = "https://github.com/example/handbook"
# 可选：自定义提交链接模板，必须包含 {hash}
commit_url = "https://github.com/example/handbook/commit/{hash}"
# 可选：自定义议题链接模板，必须包含 {number}
issue_url = "https://github.com/example/handbook/issues/{number}"

[[release_notes.groups]]
title = "新增"
patterns = ['^feat(?:\([^)]*\))?:', '^功能[：:]']

[[release_notes.groups]]
title = "修复"
patterns = ['^fix(?:\([^)]*\))?:', '^修复[：:]']

[[release_notes.groups]]
title = "性能优化"
patterns = ['^perf(?:\\([^)]*\\))?:', '^性能[：:]']
```

配置名为“新增”或“修复”的分组会替换对应默认规则；其他分组会作为新类别添加。规则按顺序匹配，每个提交只进入第一个匹配的分组。即使提交标题既不以 `feat:`、`fix:` 开头，也没有中文类型前缀，仍会保留在“其他变更”中。

草稿的默认结构如下，维护者可以直接编辑 Markdown 标题、提交列表和说明：

```markdown
# `v2.4.0` 版本更新

## 更新摘要

## 重大变更

## 新增

- 原始提交标题（提交链接；议题链接）
  - 面向用户的说明：请补充用户可感知的变化

## 修复

## 其他变更
```

## 发布 HTML、PDF 和 EPUB

`publish` 可在一次离线构建中生成可搜索的 HTML 手册、PDF、EPUB 或全部格式：

```sh
uv run doc-forge publish examples/handbook --format html --out dist/handbook
uv run doc-forge publish examples/handbook --format pdf --out dist/print --page-size A4
uv run doc-forge publish examples/handbook --format epub --out dist/reader
uv run doc-forge publish examples/handbook --format all --out dist/publication
```

可用 `--title`、`--author` 和 `--cover` 设置出版信息与本地封面图片，例如：

```sh
uv run doc-forge publish ./my-handbook --format pdf --out ./dist/print \
  --title "运维手册" --author "运维团队" \
  --cover ./my-handbook/assets/cover.png --page-size Letter
```

默认情况下，源文件夹中的 `doc-forge.toml` 标题、作者、版本与导航顺序会用于出版物，生成的文件会包含源版本和构建信息。发布使用与 HTML 手册构建相同的 Markdown 和本地资源。首次安装依赖后，构建过程不需要访问线上服务。

## 将手册保存为 EPUB

```sh
uv run doc-forge epub ./my-handbook --out handbook.epub \
  --title "运维手册" --author "运维团队"
```

EPUB 3 文件包含按 `nav_order` 排列的章节、目录链接、本地图片和易读的代码块。可在 `doc-forge.toml` 中设定标题与作者，或使用命令行选项覆盖。桌面端可用 Apple Books、Thorium Reader 或 Calibre 打开；iPhone 和 iPad 用户可将文件存入“文件”后分享到 Books；Android 用户可用 Google Play 图书或其他电子书阅读器打开。

EPUB 不支持交互式嵌入内容和脚本；这类内容会替换为提示，提醒读者在网页浏览器中查看原始目标。随附的[步道指南示例](examples/epub_export)可以构建并检查：

```sh
uv sync --extra test
export PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST="https://npmmirror.com/mirrors/playwright"
export PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT=180000
uv run playwright install chromium
uv run doc-forge epub examples/epub_export --out /tmp/doc-forge-field-guide.epub
uv run python scripts/smoke-epub-export.py
```

## CLI 帮助

查看中文主命令帮助或发布说明选项：

```sh
uv run doc-forge --help
uv run doc-forge release-notes --help
```

## 开发与检查

```sh
uv sync --extra test
export PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST="https://npmmirror.com/mirrors/playwright"
export PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT=180000
uv run playwright install chromium
uv run pytest
uv run python scripts/browser_smoke.py --source examples/handbook --reader-notes
uv run python scripts/smoke-api-reference.py
uv run python scripts/smoke-epub-export.py
uv run python scripts/smoke-slides.py
uv run python scripts/smoke_release_notes.py
uv build
```

运行 `python scripts/create_release_notes_demo.py` 可在临时目录创建带有两个标签和多类中文提交的 Git 示例仓库。
