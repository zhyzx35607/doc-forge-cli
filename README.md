# Doc Forge 文档工坊

Doc Forge 是一套本地命令行工具，把 Markdown 内容整理成可阅读、可分享的文档成品。它适合需要离线交付项目手册、培训资料、接口文档和演示稿的个人与团队。

## 功能亮点

- **离线阅读站：** 将 Markdown 目录生成带文件导航、标题目录和中文全文搜索的网站；生成后可直接打开 `index.html`，无需部署或联网。
- **Front Matter 目录：** 从 Markdown 文档的 YAML Front Matter 汇总标题、标签、日期和分类，生成可离线搜索、按标签筛选的 HTML 目录。
- **术语表：** 自动提取 Markdown 标题和加粗术语，并可补充指定词条，导出带原始来源链接的 Markdown 术语表。
- **Markdown 目录：** 从标题层级生成带可点击锚点的目录；可先预览，再导出单独文件或安全地插入、更新原文目录。
- **多格式交付：** 将文档导出为 HTML、可编辑的 DOCX、带书签的 PDF 或 EPUB 电子书。
- **演示与执行：** 从 Markdown 生成离线幻灯片或带进度保存功能的可勾选操作手册。
- **文档工作流：** 预览并应用 Markdown 文件迁移、离线检查链接；从 OpenAPI 生成接口文档；用 CSV 和模板批量生成个性化文档；提取 Markdown 表格为 CSV。
- **维护与追踪：** 检查失效链接、比较手册构建结果，并根据 Git 提交起草发行说明。

## 安装

需要 Python 3.11 或更新版本。在仓库根目录安装：

```sh
python3 -m pip install .
```

也可以使用 uv 管理环境：

```sh
uv sync
```

PDF 导出还需要系统提供 WeasyPrint 所需的 Pango、Fontconfig 等渲染库，以及简体中文字体；也可通过 `--font` 指定本地字体文件。其他常用导出功能不需要额外的前端构建工具。

## 一键体验

在仓库根目录运行下面的命令，生成可搜索的中文离线阅读站：

```sh
doc-forge site build examples/reading_site --out dist/reading-site
```

用浏览器打开 `dist/reading-site/index.html` 即可浏览示例、搜索内容并沿文档链接阅读。试着搜索“步骤是否连贯”，点击结果即可跳到《开始阅读》的“中文关键词搜索”一节。分享时复制整个 `dist/reading-site/` 目录。

也可以一键生成 Front Matter 目录：

```sh
doc-forge catalog examples/frontmatter_catalog --out dist/frontmatter-catalog.html
```

打开生成的 HTML，即可离线搜索关键词、按标签筛选；点击条目链接可打开对应的原 Markdown。源目录与输出 HTML 的相对位置会影响这些链接，请在移动或分享文件时一并保留正确的相对位置。

### 术语表

命令会自动提取文档标题和加粗术语；也可用 `--terms-file` 指定 UTF-8 纯文本清单（每行一个术语），或重复使用 `--term` 补充指定词条：

```sh
doc-forge glossary 文档目录 --terms-file 术语.txt --out 术语表.md
doc-forge glossary 文档目录 --term "离线交付" --out 术语表.md
```

省略 `--out` 时结果输出到终端；指定 `--out` 则导出 Markdown 文件，术语条目会链接回原始 Markdown 来源。完整示例见 [术语表示例](examples/glossary)。

### Front Matter 格式

在 Markdown 文件开头用 YAML Front Matter 填写目录信息，常用字段包括 `title`、`tags`、`date` 和 `category`：

```yaml
---
title: "开始阅读"
tags:
  - 入门
  - 指南
date: 2026-12-12
category: 文档入门
---
```

## 常用命令

| 需求 | 命令 |
| --- | --- |
| 构建可搜索的离线阅读站 | `doc-forge site build 文档目录 --out 输出目录` |
| 生成可搜索、可按标签筛选的 Front Matter HTML 目录 | `doc-forge catalog 文档目录 --out 输出.html` |
| 生成 Markdown 术语表并链接原始来源 | `doc-forge glossary 文档目录 --terms-file 术语.txt --out 术语表.md` |
| 从 Markdown 标题生成可点击目录 | `doc-forge toc 长文.md` |
| 构建手册并启动本机预览 | `doc-forge build 文档目录 --out 输出目录 --serve` |
| 导出离线幻灯片 | `doc-forge slides 讲稿.md --out 输出目录` |
| 生成可勾选的操作手册 | `doc-forge checklist-handbook 清单.md --out 输出目录` |
| 预览 Markdown 文件迁移 | `doc-forge move 原文件.md 目标文件.md --root 文档目录` |
| 导出 Word 文档 | `doc-forge docx 文档.md --out 文档.docx` |
| 导出 EPUB 电子书 | `doc-forge 电子书 文档目录 --output 文档.epub` |
| 批量生成个性化文档 | `doc-forge merge 模板.md 名单.csv --name-field 姓名 --out 输出目录` |
| 导出 Markdown 表格 | `doc-forge table-export 文档目录 --out csv目录` |
| 检查文档链接 | `doc-forge link-audit Markdown目录 --skip-web` |

### 链接检查

`link-audit` 递归检查指定目录中 Markdown 文档的链接和图片引用。默认也检查 HTTP(S) 网页；加上 `--skip-web` 则全程不联网，仍会检查相对路径、文内锚点（如 `#安装`）和跨文档锚点（如 `guide.md#安装`）。

下面的示例故意留下一条失效链接。更多示例见[链接检查示例目录](examples/link_audit)。

```sh
mkdir -p /tmp/docforge-demo
printf '# 首页\n\n[有效](ok.md)\n[失效](missing.md)\n' > /tmp/docforge-demo/README.md
printf '# 正文\n' > /tmp/docforge-demo/ok.md
doc-forge link-audit /tmp/docforge-demo --format html --output /tmp/docforge-report.html
doc-forge link-audit /tmp/docforge-demo --format json --only-failed
```

用浏览器离线打开 `/tmp/docforge-report.html` 可查看两条链接。第二条检查命令只向终端输出失效项：

```json
[{"path":"README.md","line":4,"url":"missing.md","reason":"目标文件不存在"}]
```

- **报告格式**：`--format html` 和 `--format json` 默认列出所有已检查的链接，加 `--only-failed` 只保留失败项。`terminal`（默认）和 `markdown` 始终只列出失败项。
- **输出位置**：默认输出到终端，`--output 文件路径` 将报告写入文件。旧用法 `--report 报告.md` 仍可在显示终端结果的同时导出 Markdown，与 `--output` 不能同时使用。
- **退出码**：`0` 表示全部通过，`1` 表示发现失效链接（如本例，报告仍会生成），`2` 表示参数或执行错误。

**逐项修复**：JSON 数组中的每一项都用 `path`（相对于检查目录的源文件路径）和 `line`（行号）定位原文。核对链接目标 `url`，按 `reason` 中的中文原因修正路径或锚点（有效链接的 `reason` 为 `null`）。本例可将 `README.md` 第 4 行的 `missing.md` 改为 `ok.md`，再运行两条检查命令，确认退出码为 `0`。

检查全部命令和参数：

```sh
doc-forge --help
doc-forge 命令 --help
```

例如，`doc-forge pdf 文档.md --out 文档.pdf` 可将单篇 Markdown 导出为带目录书签的 PDF；`doc-forge publish 文档目录 --format all --out 发布文件` 可一次生成 HTML、PDF 和 EPUB。PDF 需要上方提到的系统渲染依赖。

### Markdown 标题目录

`toc` 按 Markdown 标题层级生成可点击锚点，默认包含 1–3 级标题。省略写入选项时只在终端预览，不会改动原文；`--out` 将目录写入明确指定的新 Markdown 文件，并使用相对链接跳回输入文档；`--in-place` 则在原文标题后插入目录。重复执行 `--in-place` 会更新 Doc Forge 管理的目录区块，不会重复添加。可用 `--max-depth 1` 至 `--max-depth 6` 调整层级。

下面的命令可直接复制运行：

```sh
demo_dir="$(mktemp -d)"
cp examples/heading_index/示例文档.md "$demo_dir/示例文档.md"

# 预览目录；此命令不修改示例文档。
doc-forge toc "$demo_dir/示例文档.md"

# 将目录单独写入新文件，并查看生成的可点击 Markdown 链接。
doc-forge toc "$demo_dir/示例文档.md" --out "$demo_dir/目录.md"
cat "$demo_dir/目录.md"

# 在副本原文中插入目录；再次运行会更新该区块。
doc-forge toc "$demo_dir/示例文档.md" --in-place
```

中文标题会保留在锚点中；重复标题会依次获得 `-1`、`-2` 等后缀。完整示例见[标题目录示例](examples/heading_index/README.md)。

### Markdown 文件迁移

`move` 默认只预览，不改动文件或目录。加上 `--apply` 后，命令会移动文件，更新其他文档中指向它的链接，调整它引用的文档和图片的相对路径，并自动执行离线链接检查（相当于 `link-audit 文档目录 --skip-web`）。

`--root` 指定文档根目录（默认当前目录）。原文件和目标文件可用相对于该目录的路径，也可用根目录内的绝对路径。目标须写完整的 `.md` 文件名；应用时会创建缺少的父目录。**若目标已存在，命令会报错，不会覆盖文件。**

安装后，在仓库根目录运行以下命令即可一键验证迁移功能：

```sh
python scripts/smoke_document_move.py
```

也可以手动体验。先把示例复制到新的临时目录并预览迁移：

```sh
demo_root="$(mktemp -d)"
cp -R examples/document_move/. "$demo_root"
doc-forge move "草稿/旧稿/快速入门.md" "指南/快速入门.md" --root "$demo_root"
```

确认预览后，在同一终端应用迁移并复查链接：

```sh
doc-forge move "草稿/旧稿/快速入门.md" "指南/快速入门.md" --root "$demo_root" --apply
doc-forge link-audit "$demo_root" --skip-web
```

应用后，`项目首页.md` 中的入门链接应指向 `指南/快速入门.md#准备清单`，本地图片仍可打开，代码块保持原样。完整布局和预期链接见[Markdown 文件迁移示例](examples/document_move/README.md)。

## 文档与示例

- [离线阅读站示例](examples/reading_site)
- [离线手册示例](examples/handbook)
- [术语表示例](examples/glossary)
- [Markdown 标题目录示例与用法](examples/heading_index/README.md)
- [幻灯片示例与写法](examples/slides_export/README.md)
- [EPUB 示例与说明](examples/epub_export/README.md)
- [Word 导出示例与说明](examples/docx_export/README.md)
- [PDF 导出示例与说明](examples/pdf_export/README.md)
- [表格导出示例与说明](examples/table_export/README.md)
- [操作清单示例与说明](examples/checklist_handbook/README.md)
- [Markdown 文件迁移示例与说明](examples/document_move/README.md)

Markdown 文档中的相对链接和图片会随构建处理；需要离线交付的素材请保存在源文档目录中。生成后请整体复制输出目录，以保留页面依赖的样式、脚本、图片和搜索数据。

## 开发与测试

安装测试依赖后运行测试套件：

```sh
uv sync --extra test --locked
uv run playwright install chromium
uv run pytest
```

完整 CI 还会运行 `scripts/` 和示例目录中的功能 smoke 检查，以及 `uv build`。PDF 导出需要安装上方列出的系统渲染依赖；测试中的浏览器 smoke 检查需要 Playwright Chromium。
