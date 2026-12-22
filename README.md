# Doc Forge 文档工坊

Doc Forge 是一套本地命令行工具，用于将 Markdown 整理成可阅读、可分享的文档成品。它可以把整个文档目录构建成带导航、标题目录和中英文全文搜索的离线阅读站，也可以将 Markdown 导出为单个自包含 HTML、Word、PDF 或 EPUB 文件；此外还提供图片替代文本检查、链接审计、代码片段同步等文档维护工具，适合交付项目手册、培训资料、接口文档和演示稿。

**快速入口** [快速开始](#快速开始) · [功能亮点](#功能亮点) · [图片替代文本检查](#图片替代文本检查) · [标题检查](#标题检查) · [离线 HTML 导出](#离线-html-导出) · [可打印单页手册](#目录生成可打印单页手册) · [多页手册整本打印](#多页手册整本打印) · [Word 导出](#导出为-word-文档) · [链接检查](#一键检查链接) · [冷启动验证](#冷启动冒烟验证) · [章节提取](#markdown-章节提取) · [标题重命名](#markdown-标题重命名) · [本地文档逐段比较](#本地文档逐段比较) · [离线阅读站](#多篇离线阅读站) · [离线站点打包](#离线站点打包) · [离线交付 ZIP](#离线交付-zip) · [开发与测试](#开发与测试)

## 快速开始

需要 Python 3.11 或更新版本。推荐使用 uv，在仓库根目录安装项目依赖：

```sh
export UV_NO_EDITABLE=1
uv sync --locked --no-editable
```

将示例文档目录生成可离线搜索的阅读站：

```sh
uv run doc-forge site build examples/reading_site --out dist/reading-site
```

双击 `dist/reading-site/index.html`，通过浏览器的 `file://` 地址即可离线阅读和搜索，无需启动服务器。发布或分享时请复制整个 `dist/reading-site/` 目录，或按下文的[离线站点打包](#离线站点打包)生成 ZIP。

在已有 Chromium 浏览器的环境中，可用以下单条命令构建 wheel、安装到全新临时环境，再从源码目录外调用正式 CLI。脚本会生成目录和 ZIP 两种离线文档包，并以断网浏览器验证中英文正文搜索、结果跳转、站内链接和本地资源：

```sh
uv run --extra test --locked python scripts/smoke_docforge_current_ci_recovery.py
```

复验只使用已安装的 Chromium，不会下载浏览器；wheel、隔离环境、完整命令输出、报告和截图保存在 `$TMPDIR/doc-forge-current-ci-recovery-*`。未设置 `TMPDIR` 时使用系统临时目录。CI 也会运行上述统一复验，并上传“离线包搜索验证记录”和“发行包安装验证记录”供下载检查。依赖与浏览器准备见[离线站点打包](#离线站点打包)，完整临时环境设置和其他安装方式见下文。

本次 CI 故障诊断、安装后完整验证输出和断网浏览截图见[复验记录](docs/evidence/current-ci-recovery/README.md)。

## 功能亮点

- **离线 HTML 导出** 将单篇、多篇 Markdown 或整个文档目录导出为一个 HTML 文件，内嵌样式与本地图片，并生成可点击的标题目录。接收者可双击文件离线阅读，或通过浏览器打印为纸质手册或 PDF。
- **离线阅读站：** 将 Markdown 目录生成带文件导航、标题目录和中英文全文搜索的网站；搜索索引与页面资源保存在输出目录中，可直接打开 `index.html` 使用，无需部署或联网。
- **整本手册打印：** `site build` 和多篇 `html --bundle` 导出同时生成整本打印页；从首页或任一章节导航点击“打印整本手册”，再用浏览器打印或另存为 PDF，移动整个文档包后仍可离线使用。
- **离线站点打包：** 校验已生成站点的页面、搜索索引、相对链接和静态资源，再复制为目录或 ZIP，解压后可直接打开 `index.html`。
- **离线交付 ZIP：** 将明确选择的 Markdown 原文及其实际引用的本地图片按根目录相对路径打包；先列清单和外部链接报告，不扫描整个目录或下载网络资源。
- **Markdown 导航页：** 递归整理 Markdown 文档目录，按文件夹层级生成带相对文件链接和标题锚点的 Markdown 导航页；文档标题取首个一级标题，没有一级标题时使用文件名。
- **Front Matter 目录：** 从 Markdown 文档的 YAML Front Matter 汇总标题、标签、日期和分类，生成可离线搜索、按标签筛选的 HTML 目录。
- **术语表：** 自动提取 Markdown 标题和加粗术语，并可补充指定词条，导出带原始来源链接的 Markdown 术语表。
- **Markdown 目录：** 从标题层级生成带可点击锚点的目录；可先预览，再导出单独文件或安全地插入、更新原文目录。
- **多格式交付：** 将文档导出为 HTML、可编辑的 DOCX、带书签的 PDF 或 EPUB 电子书。
- **本地文档逐段比较：** 比较 Markdown、TXT 和 DOCX 文档，在终端列出新增、删除和修改的段落及其来源，并可导出 Markdown 差异报告；相同内容和无法读取的文件都会给出明确提示。
- **演示与执行：** 从 Markdown 生成离线幻灯片或带进度保存功能的可勾选操作手册。
- **代码片段同步：** 将 Markdown 中标记的代码围栏与源文件同步，支持先检查差异，再明确写入更新。
- **图片替代文本检查：** 扫描 Markdown 图片，列出缺少替代文本的图片及其源文件位置，便于完善无障碍说明。
- **本地链接检查：** 离线检查 Markdown 中的相对文件链接、图片引用和标题锚点，列出失效链接的文本、源文件、行号、目标和原因。
- **标题检查：** 检查单篇 Markdown 或文档目录中的标题层级跳级、重复标题和潜在锚点冲突，报告列出文件路径与标题所在行号。
- **孤立页面检查：** 扫描 Markdown 文档目录，找出没有被目录内其他文档链接引用的页面；结果可显示在终端或保存为 Markdown 报告。
- **文档工作流：** 重命名 Markdown 标题并更新项目内链接；预览并应用 Markdown 文件迁移；从 OpenAPI 生成接口文档；用 CSV 和模板批量生成个性化文档；提取 Markdown 表格为 CSV。
- **章节提取：** 列出长文中的标题与唯一选择 ID，按需将单个或多个章节导出为一份独立 Markdown，包含子章节并复制所需的本地图片。
- **长文拆分：** 按所选标题层级预览并拆分单篇 Markdown，生成分章文件和目录；确认后再明确应用。
- **维护与追踪：** 检查失效链接、比较手册构建结果，并根据 Git 提交起草发行说明。

## 安装

需要 Python 3.11 或更新版本，CI 使用 Python 3.12。在仓库根目录运行以下命令，为安装和验证创建一个新的临时目录。在同一终端运行后续命令。

```sh
mkdir -p "${TMPDIR:-/tmp}"
TMPDIR="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge.XXXXXX")"
export TMPDIR
export UV_PROJECT_ENVIRONMENT="$TMPDIR/venv"
export UV_NO_EDITABLE=1
export UV_CACHE_DIR="$TMPDIR/uv-cache"
export PIP_CACHE_DIR="$TMPDIR/pip-cache"
export XDG_CACHE_HOME="$TMPDIR/cache"
export PYTHONPYCACHEPREFIX="$TMPDIR/pycache"
export PYTEST_ADDOPTS="-o 'cache_dir=$TMPDIR/pytest-cache'"
```

以上设置把虚拟环境、包缓存、Python 字节码和测试缓存放在 `$TMPDIR` 下，避免在源码目录生成 `.venv` 或测试缓存；`UV_NO_EDITABLE=1` 使后续 `uv run` 继续使用非 editable 安装，与 CI 和安装验收保持一致。浏览器验证单独复用已有的共享 Chromium 缓存，不下载浏览器，路径见[开发与测试](#开发与测试)。

推荐用 uv 按仓库中的 `uv.lock` 安装项目。 [安装 uv](https://docs.astral.sh/uv/getting-started/installation/)

```sh
uv sync --locked --no-editable
. "$UV_PROJECT_ENVIRONMENT/bin/activate"
doc-forge --help
```

也可以用 Python 自带的 `venv` 和 pip 安装到同一个临时目录。

```sh
python3 -m venv "$UV_PROJECT_ENVIRONMENT"
. "$UV_PROJECT_ENVIRONMENT/bin/activate"
python -m pip install .
doc-forge --help
```

激活环境后可直接运行 `doc-forge`。使用 uv 时，也可以在仓库根目录执行 `uv run doc-forge …` 或 `uv run python …`。

Word 导出所需的 `python-docx` 是项目依赖，运行 `python -m pip install .` 或 `uv sync --locked --no-editable` 时会一并安装，无需单独安装。生成 DOCX 不需要安装 Word 或 LibreOffice；打开和编辑成品时再使用这些办公软件。

`check-links` 随 `doc-forge` 一同安装，无需额外依赖。激活虚拟环境后运行 `doc-forge check-links --help` 查看用法。

PDF 导出还需要系统提供 WeasyPrint 所需的 Pango、Fontconfig 等渲染库，以及简体中文字体；也可通过 `--font` 指定本地字体文件。其他常用导出功能不需要额外的前端构建工具。

代码片段同步随 `doc-forge` 命令一同安装，无需额外依赖。安装后可用 `doc-forge sync-snippets Markdown文件 --check` 检查文档中的代码片段是否与源文件一致；在仓库内使用 `uv run` 时无需单独安装命令。

Markdown 导航页可通过 `doc-forge toc` 生成，无需额外安装步骤。旧命令 `nav-index` 仍作为兼容入口保留；新用法及其安全更新规则见下文。

## 一键运行示例

完成安装并激活环境后，运行下方命令，在临时目录创建 Markdown 并导出 HTML。 [安装说明](#安装)

```sh
demo_dir="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-demo.XXXXXX")"
cat > "$demo_dir/开始阅读.md" <<'EOF'
# 开始阅读

Doc Forge 可以把 Markdown 转换为可离线阅读的 HTML。

## 下一步

用浏览器打开生成的 HTML 文件即可阅读。
EOF

doc-forge html "$demo_dir/开始阅读.md"
```

用浏览器打开命令打印的 `开始阅读.html`，点击目录中的“下一步”即可跳转到该节。

## 一键体验

### 冷启动冒烟验证

准备好 Python 和 uv 后，先按[安装](#安装)一节配置临时目录，再在仓库根目录依次运行完整测试和冒烟检查。浏览器检查复用 `~/.cache/ms-playwright` 中已有的 Chromium；若缓存位于其他目录，请将下方路径改为现有缓存目录。

```sh
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}"
uv sync --extra test --locked --no-editable
uv run pytest
bash scripts/smoke_cli.sh
python scripts/smoke_split_chapters.py --cold-start --output "$TMPDIR/split-chapters"
python scripts/smoke_markdown_bundle.py
python scripts/smoke_assemble_handbook.py --clean-install
```

`scripts/smoke_cli.sh` 依次同步锁定的测试依赖、验证安装生成的 `doc-forge --help`、运行标题重命名和断网 HTML 检查；任一步失败即停止并返回非零。它沿用当前终端的 `$TMPDIR`、`UV_PROJECT_ENVIRONMENT` 和 `UV_CACHE_DIR`；未设置时会在系统临时目录创建独立工作区。CI 将 `$TMPDIR` 设在 GitHub Actions runner 的临时目录中，本地验证可按[安装](#安装)一节将环境与缓存放在独立临时目录。浏览器验证复用已有 Chromium，不会下载浏览器。

- 标题重命名检查依次预览、应用并审计链接，日志保留预览前后的快照及实际修改。 [手动验证步骤](#markdown-标题重命名)
- 断网 HTML 检查删除临时源文档和图片后，通过 `file://` 打开生成文件，验证中文内容、内嵌图片和页内跳转，并保存截图。 [离线阅读验证](#离线-html-导出)
- 拆分脚本验证预览、章节目录和跨章节链接，将结果保存在 `$TMPDIR/split-chapters`。再次运行时，为 `--output` 指定一个尚不存在的路径。
- `smoke_markdown_bundle.py` 通过真实 CLI 验证多文件汇编的输入顺序、目录锚点和正文，并清理临时输出；`smoke_assemble_handbook.py` 进一步检查资源链接与渲染结果。

| 验证产物 | 单独运行功能脚本或综合脚本 | CI（runner 临时目录） |
| --- | --- | --- |
| 标题重命名完整日志 | `$TMPDIR/doc-forge-heading-rename/verification.log` | runner 临时目录中的 `doc-forge-heading-rename/verification.log` |
| 自包含离线 HTML | `$TMPDIR/offline-html-smoke/离线交付指南.html` | runner 临时目录中的 `offline-html-smoke/离线交付指南.html` |
| 断网阅读截图 | `$TMPDIR/offline-html-smoke/离线阅读.png` | runner 临时目录中的 `offline-html-smoke/离线阅读.png` |
| 长文拆分结果 | `$TMPDIR/split-chapters/` | 不在综合脚本中运行 |

### 一键检查链接

用 `doc-forge check-links 文档.md` 检查单篇 Markdown，或用 `doc-forge check-links 文档目录` 递归检查其中的 Markdown 文件。检查范围包括相对文件链接、图片引用、文内标题锚点（如 `#安装`）和跨文档标题锚点（如 `guides/maintenance.md#恢复流程`）。命令全程离线，不修改源文档。HTTP(S) 等外部 URL 会被跳过，终端会提示外部 URL 未检查。

安装并激活虚拟环境后，在仓库根目录运行以下命令，检查示例文档的临时副本。

```sh
demo_dir="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-link-check.XXXXXX")"
cp -R examples/link_audit/documents "$demo_dir/documents"
doc-forge check-links "$demo_dir/documents"
```

首次检查发现失效链接，退出码为 `1`。`文件:行号` 用于定位源文档，箭头右侧依次是目标和失效原因。

```text
链接检查完成，发现 2 个失效链接。
index.md:6  缺失指南 → guides/missing.md  目标文件不存在
index.md:8  不存在的标题 → guides/maintenance.md#不存在的小节  标题锚点不存在
外部 URL 未检查。
```

如果失效链接含百分号编码，命令会显示解码后的可读目标，并在其后追加 `（原始链接：...）`，原样保留源 Markdown 中的链接地址，便于搜索和定位原文。

编辑 `$demo_dir/documents/index.md`，按下表修正两个链接目标。

| 位置 | 原目标 | 修正后的目标 |
| --- | --- | --- |
| 第 6 行 | `guides/missing.md` | `guides/maintenance.md` |
| 第 8 行 | `guides/maintenance.md#不存在的小节` | `guides/maintenance.md#恢复流程` |

在同一终端复查。未发现失效的本地链接时，命令会显示“链接检查完成，未发现失效链接。”并返回 `0`。

```sh
doc-forge check-links "$demo_dir/documents"
```

参数或执行错误时返回 `2`。已有脚本仍可使用 `link-audit`。[链接审计报告](#链接检查)支持更多输出格式。

在仓库根目录运行以下完整验证。脚本从源码目录外调用安装后的 `doc-forge`，依次验证有效链接、缺失文件、缺失章节与修复复验，并输出命令、完整结果及退出码；还会对照实际站点的中文和重复标题锚点，并确认检查未修改源文档。

```sh
python -m pip install . && python scripts/smoke_handbook_link_proofreading.py
```

### 图片替代文本检查

用 `doc-forge image-alt-check 文档.md` 检查单篇 Markdown，或将文档目录作为参数递归检查其中的 `.md`、`.markdown` 和 `.mdown` 文件。图片替代文本为空或只包含空白字符时会列为问题。每条结果显示相对源文件路径、从 1 开始的行号和图片 URL；检查不会修改源文档。

```sh
doc-forge image-alt-check README.md
doc-forge image-alt-check 文档目录
```

例如，目录中的 `index.md` 第 4 行和 `nested/chapter.markdown` 第 1 行缺少替代文本时，输出如下：

```text
发现 2 个缺少替代文本的图片：
index.md:4  assets/empty.svg
nested/chapter.markdown:1  ../assets/blank.svg
```

没有发现问题时，命令显示“未发现缺少替代文本的图片。”并返回 `0`；发现问题时返回 `1`；输入无效或执行失败时返回 `2`。

### 离线 HTML 导出

在仓库根目录运行以下命令，将包含本地图片的示例导出到临时目录。 [离线交付指南](examples/offline_html/离线交付指南.md)

```sh
demo_dir="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-html.XXXXXX")"
doc-forge html examples/offline_html/离线交付指南.md --out "$demo_dir/离线交付指南.html"
delivery_dir="$demo_dir/交付"
mkdir -p "$delivery_dir"
cp "$demo_dir/离线交付指南.html" "$delivery_dir/"
printf '交付文件：%s\n' "$delivery_dir/离线交付指南.html"
```

输入支持 `.md`、`.markdown` 和 `.mdown` 文件，或包含这些文件的单个文档目录；文件内容须为非空的 UTF-8 Markdown。用 `--out`、`--output` 或 `-o` 指定 `.html` 或 `.htm` 输出。只有单个 Markdown 文件时可以省略输出路径，命令会在源文件旁生成同名 `.html` 文件。输入多篇或整个目录时须指定输出路径。

有标题时，命令默认在正文前生成可点击的目录。可显式传入 `--toc`，或用 `--no-toc` 关闭目录。双击生成的 HTML 即可离线阅读中文正文、代码块和表格，并查看已内嵌的本地图片。示例将单个 HTML 复制到交付目录；分享正文和已内嵌图片时只需交付这一份文件，无需附带 Markdown 或图片目录。普通本地文件链接所指向的文件或附件不会内嵌或随 HTML 复制，搬移后链接可能失效。

源文件缺失、内容为空或全是空白、文件格式无效、本地图片缺失、输出指向任一源文件或无法写入时，命令向标准错误打印中文原因并返回 `2`。命令只读取 Markdown，并在完整生成 HTML 后才写入目标路径。成功时返回 `0`。

Markdown 中的原始 HTML 按文本展示，页面使用内嵌样式。HTTP(S) 外链保留原地址并附中文提示，点击才会访问。

HTTP(S) 远程图片会显示“外部图片，需联网查看”的占位提示。若要离线查看图片，请先保存到本地再引用。 [单篇离线 HTML 示例](examples/offline_html/README.md)

#### 本地图片便携单文件

使用 `--portable` 可明确导出包含内嵌样式和本地图片的单个 HTML 文件。安装并激活环境后，在仓库根目录运行以下[便携图片示例](examples/portable_html/README.md)，其中包含中文文件名、两级标题和两张本地图片：

```sh
demo_dir="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-portable-html.XXXXXX")"
doc-forge html examples/portable_html/便携图片示例.md --portable --out "$demo_dir/便携图片示例.html"
printf '用浏览器打开：%s\n' "$demo_dir/便携图片示例.html"
```

只需复制生成的 `便携图片示例.html` 到其他位置，即可断网双击阅读；无需携带源 Markdown 或图片目录。请检查中文正文、目录跳转和两张图片。默认单文件导出也会内嵌本地图片；`--portable` 不会把任意资源完整打包：HTTP(S) 图片不会下载，页面保留中文占位提示，命令行给出警告；普通本地附件不会自动内嵌。缺失的本地图片会报告中文源文件、行号和图片引用，并停止导出。

#### Markdown 导出为离线 HTML 文档包

若希望将 HTML 页面和本地图片作为一个可复制的目录交付，可使用 `--bundle`。该模式支持单篇 Markdown 文件，也支持在命令行中明确列出的多篇 Markdown；必须用 `--out` 指定新建或空的输出目录，不会覆盖已有目录中的交付文件或个人笔记。单篇输入的导出方式如下：

```sh
demo_dir="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-html-bundle.XXXXXX")"
bundle_dir="$demo_dir/离线交付包"
doc-forge html examples/offline_html/离线交付指南.md --bundle --out "$bundle_dir"
delivery_dir="$demo_dir/交付"
mkdir -p "$delivery_dir"
cp -R "$bundle_dir" "$delivery_dir/"
printf '用浏览器打开：%s\n' "$delivery_dir/离线交付包/index.html"
```

单篇文档包的输出目录包含入口页面 `index.html` 和保存本地图片的 `_images/` 子目录。图片引用按源 Markdown 文件所在目录解析，沿用单文件 HTML 导出的本地文件访问范围，支持中文文件名、带空格路径和不同目录下的同名图片。页面中的图片使用相对路径，源 Markdown 与图片不会被修改；交付时应复制整个文档包目录，保留 `index.html` 与 `_images/` 的相对位置。接收者双击 `index.html` 即可离线阅读，无需安装 Doc Forge 或启动服务器。普通本地文件链接所指向的文件或附件不会复制到文档包，搬移后链接可能失效。HTTP(S) 远程图片不会下载到包内，离线时无法查看；缺失的本地图片会报告源文件、行号和图片引用，并停止导出，不会留下不完整文档包。

也可以将明确列出的多篇 Markdown 导出为一个离线文档包。导航按命令行的输入顺序排列，每篇文档生成独立页面；来自不同目录的同名文档会使用不同的输出路径，不会相互覆盖。仅本次输入之间的相对 Markdown 链接会改写为包内 HTML 链接，并保留章节锚点。下面两章包含中文互链和本地配图，通过正式的 `doc-forge html 源文件... --bundle --out 输出目录` 导出后，将整个多页目录包搬移到更深的含空格路径；在仓库根目录运行，注意为路径保留引号：

```sh
demo_dir="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-html-bundle.XXXXXX")"
bundle_dir="$demo_dir/初次 交付/离线 手册"
doc-forge html \
  "examples/assemble-handbook/文档/01-接班准备.md" \
  "examples/assemble-handbook/文档/02-交班恢复.md" \
  --bundle --out "$bundle_dir"
delivery_dir="$demo_dir/最终 交付/客户 资料/多层 目录"
mkdir -p "$delivery_dir"
mv "$bundle_dir" "$delivery_dir/离线 手册"
printf '用浏览器打开：%s\n' "$delivery_dir/离线 手册/index.html"
```

双击上面打印的新位置 `离线 手册/index.html`，通过 `file://` 离线打开首页，进入章节后检查配图、点击中文互链并跳转到对应小节；无需联网、启动服务器或保留源 Markdown。多篇文档包还会在根目录生成 `print.html`，首页和每章导航均提供“打印整本手册”入口，操作见[多页手册整本打印](#多页手册整本打印)。交付时复制整个 `离线 手册/` 目录，以保留入口、各章页面、打印页、`_images/` 和相对链接，不要只复制 `index.html`。未列为输入的本地文档或附件会给出警告，但不会自动沿链接遍历或复制；示例中的 `轮值联络表.txt` 警告属于预期结果。需要交付的其他 Markdown 文档应明确列为输入，普通附件仍需另行整理。

按[开发与测试](#开发与测试)准备好测试依赖与本地 Chromium 后，可在仓库根目录运行互链离线手册验收：

```sh
python3 scripts/smoke_linked_markdown_handbook.py
```

**中文图片包搬移复验：** 准备 Python 3.11+ 与 uv 后，先按[安装](#安装)一节配置新的临时目录，再在仓库根目录执行以下命令，将项目和测试依赖按锁文件非 editable 安装到干净环境。浏览器复用 `PLAYWRIGHT_BROWSERS_PATH` 指向的现有 Chromium 缓存；默认使用 `~/.cache/ms-playwright`，缓存位于其他目录时请修改该路径。

```sh
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}"
uv sync --extra test --locked --no-editable
. "$UV_PROJECT_ENVIRONMENT/bin/activate"
python scripts/smoke_docforge_offline_images_recovery.py --launch
```

`--launch` 才会实际调用安装后的 `doc-forge html`、搬移目录包并启动无头 Chromium；省略时只显示帮助。脚本创建带本地图片和中文互链的两篇 Markdown，将包移动到更深的含空格路径并删除临时源文件，再断网通过 `file://` 检查图片解码、双向链接和中文锚点，保留 CLI 日志、JSON 报告与截图。可用 `--artifacts "证据 父目录"` 指定证据父目录，每次运行会新建独立子目录；默认保存在系统临时目录。脚本不会安装或下载浏览器，缺少可用 Chromium 时会失败；首次准备浏览器请参照[开发与测试](#开发与测试)。

CI 显式传入 `--launch` 执行此链路，并上传“中文图片包搬移浏览记录”（完整日志、退出码报告、四张截图与搬移后的目录包）。历史红灯原始日志、提交与检查结论见[本轮复验记录](docs/evidence/offline-images-recovery-round2/README.md)。

#### 多篇 Markdown 合并为一个 HTML

正文按命令中给出的文件顺序编排，目录涵盖各篇的标题。相对图片路径以引用它的 Markdown 文件所在目录为基准。

```sh
demo_dir="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-merge-html.XXXXXX")"
printf '# 准备材料\n\n收集手册正文和配图。\n' > "$demo_dir/准备.md"
printf '# 检查交付\n\n在浏览器中检查生成的 HTML。\n' > "$demo_dir/检查.md"
doc-forge html "$demo_dir/准备.md" "$demo_dir/检查.md" --output "$demo_dir/交付手册.html"
```

#### 目录生成可打印单页手册

目录模式递归读取 Markdown，按网站导航顺序合并为单个 HTML，并读取源目录中 `doc-forge.toml` 的 `title` 和 `nav_order`。`--title` 可覆盖默认标题，同时用于正文页首和浏览器标签页；显式传入多篇文件时，正文仍严格遵循命令参数顺序。

准备好 Python 3.11+ 和 uv 后，可在仓库根目录复制运行以下完整流程。命令会按锁文件安装依赖，并以非 editable 方式安装项目；虚拟环境和成品均放在临时目录，不需要启动服务器：

```sh
mkdir -p "${TMPDIR:-/tmp}"
TMPDIR="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-printable.XXXXXX")"
export TMPDIR
export UV_PROJECT_ENVIRONMENT="$TMPDIR/venv"
export UV_CACHE_DIR="$TMPDIR/uv-cache"
export PYTHONPYCACHEPREFIX="$TMPDIR/pycache"
uv sync --locked --no-editable
. "$UV_PROJECT_ENVIRONMENT/bin/activate"
doc-forge html examples/handbook -o "$TMPDIR/客户手册.html" --title "客户培训手册"
python - "$TMPDIR/客户手册.html" <<'PY'
import sys
import webbrowser
from pathlib import Path

webbrowser.open(Path(sys.argv[1]).resolve().as_uri())
PY
```

若浏览器未自动打开，双击命令输出的 `客户手册.html` 即可。先点击目录检查章节跳转，再按 `Ctrl+P`（macOS：`Command+P`）打开打印预览，选择打印机或“另存为 PDF”。打印样式保留目录和正文，隐藏标题旁的 `#` 操作标记。PDF 由浏览器打印功能生成，不依赖额外的 PDF 服务或打印脚本。

分享时只需交付这一份 HTML，无需附带 Markdown、配图目录或站点资源目录；本地图片已经内嵌，远程图片仍遵循上文的占位提示规则。

#### 冒烟验证

激活环境后，在仓库根目录运行命令行冒烟脚本，检查生成内容和失败时的退出码。

```sh
python scripts/smoke_markdown_html_export.py
```

断网冒烟验证使用 uv 环境和已经安装的 Playwright Chromium，不会下载浏览器。使用[安装](#安装)一节配置的临时目录，在仓库根目录运行以下命令，分别验证离线 HTML 和可打印单页手册；完整冷启动流程会由 `scripts/smoke_cli.sh` 同时验证标题重命名：

```sh
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}"
uv sync --extra test --locked --no-editable
bash scripts/smoke_offline_html.sh
python scripts/smoke_printable_manual.py
```

其他环境可将 `PLAYWRIGHT_BROWSERS_PATH` 指向已有缓存；未设置时，脚本默认查找 `~/.cache/ms-playwright`。找不到可用浏览器时验证会报错，不会尝试联网安装。生成的 HTML 和截图保存在 `$TMPDIR/offline-html-smoke/`，截图文件名为 `离线阅读.png`。验证会检查 PNG 文件头和非零尺寸。CI 截图可从该次运行的“离线阅读截图”产物下载。

可打印手册验证另将成品和屏幕、打印样式截图保存为 `$TMPDIR/doc-forge-printable-manual/manual.html`、`$TMPDIR/doc-forge-printable-manual/screen.png` 和 `$TMPDIR/doc-forge-printable-manual/print.png`。CI 会将屏幕截图和打印样式截图分别作为“可打印手册屏幕截图”和“可打印手册打印截图”产物上传，可从该次运行下载。

#### 长文可点击目录

下面的示例在临时目录中生成一篇带多级标题、重复标题和本地配图的长文，再导出带可点击目录的 HTML。

```sh
demo_dir="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-toc.XXXXXX")"
mkdir -p "$demo_dir/assets" "$demo_dir/导出"
cp examples/offline_html/assets/交付流程.svg "$demo_dir/assets/交付流程.svg"
cat > "$demo_dir/长文.md" <<'EOF'
# 长文交付指南

这是一份带多级标题、重复标题和本地图片的离线长文示例。

![交付流程](assets/交付流程.svg)

## 准备阶段

### 整理材料

确认正文、表格和图片已经准备完成。

## 核对清单

检查第一阶段的交付内容。

### 文件完整性

确认本地图片能够正常显示。

## 交班阶段

### 最终确认

断网打开导出的 HTML 再检查一次。

## 核对清单

检查第二阶段的交付内容。
EOF

doc-forge html "$demo_dir/长文.md" --toc --out "$demo_dir/导出/长文.html"
printf '生成文件：%s\n' "$demo_dir/导出/长文.html"
```

用浏览器打开生成的 `长文.html`，目录中的每一项都可直接跳到对应章节。重复的“核对清单”会获得独立锚点 `#核对清单` 和 `#核对清单-1`，因此两处标题都可以准确定位。标题旁的 `#` 也是章节永久链接；点击可定位到该标题，或右键选择“复制链接地址”复制章节地址。通过本地文件打开时复制出的地址是 `file://` URL，其中包含当前机器上的文件路径，因此移动 HTML 后应重新复制章节链接。

本地图片仍按源 Markdown 所在位置解析；示例中的 `assets/交付流程.svg` 会在导出时内嵌到 HTML 中。生成后即使只移动 `长文.html`，不再携带 Markdown 或 `assets/` 目录，也仍可离线阅读正文和图片。目录与标题链接同样不依赖脚本：页面不会加载 JavaScript、CDN、外部字体或其他网络资源。

可用针对该功能的测试做一次快速验收：

```sh
pytest tests/test_clickable_document_toc.py
```

### Markdown 集合静态站点

`doc-forge site-export 文档目录 --out 站点目录` 递归读取目录中的 `.md`、`.markdown` 和 `.mdown` 文件，一次导出为可离线阅读的静态站点，并生成本地全文搜索索引。先按[安装](#安装)安装并激活环境，再在仓库根目录运行以下示例。

```sh
doc-forge site-export examples/site_export --out dist/markdown-site
```

站点保留源目录层级，按文件夹组织侧边目录，并提供“首页”“上一篇”“下一篇”导航。源目录根部有 `index.md`（或同名 `.markdown`、`.mdown` 文件）时将其用作首页，否则自动生成文档入口页。Markdown 页间的相对链接会转换为对应 HTML 链接，并保留章节锚点。本地图片和附件等静态资源按原相对路径复制到站点目录，源 Markdown 和资源文件保持原样。

**使用本地搜索：** 在页面的“站内搜索”框输入中文标题或正文关键词，也可用空格分隔多个词。例如搜索 `发布 归档包`，可找到标题为“发布离线站点”、正文含“归档包”的示例页面；所有词都须出现在同一页，但可分布在标题与正文或不同段落中，不必连续出现。结果展示命中摘要，点击可跳转至对应页面或章节；无匹配时显示“没有找到匹配内容”。搜索索引和程序随站点生成，在浏览器本地运行，不依赖云搜索、模型服务或额外后端；修改源文档后，重新运行导出命令即可更新搜索内容。

用浏览器打开 `dist/markdown-site/index.html` 即可阅读和搜索；也可启动本机预览，然后访问 `http://127.0.0.1:8000/`。

```sh
python -m http.server 8000 --bind 127.0.0.1 --directory dist/markdown-site
```

按 `Ctrl+C` 停止预览。也可将整个站点放到网站子目录（如 `/handbook/`）下；保留目录结构即可，嵌套页面的搜索结果、脚本和图片仍通过相对路径定位。

输出目录须与源目录分开，分享时复制整个 `dist/markdown-site/` 目录。安装并激活环境后，可在仓库根目录运行端到端冒烟检查。

```sh
python scripts/smoke_markdown_site.py
```

### 多篇离线阅读站

将 Markdown 文档目录生成带文件导航、页内标题目录和中英文全文搜索的静态阅读站。先按[安装](#安装)安装并激活环境，然后在仓库根目录运行：

```sh
doc-forge site build examples/reading_site --out dist/reading-site
```

`examples/reading_site` 是示例 Markdown 源目录；可将其替换为自己的文档目录。构建时会重新生成 `dist/reading-site`，请使用与源目录分开的输出目录，并确认其中没有需要保留的文件。

构建结果还包含根目录的整本打印页，通常名为 `print.html`，重名时按下文规则自动改名。首页和每章导航中的“打印整本手册”会打开包含全部章节的打印页，不必逐章打印或另行汇编 Markdown，操作见[多页手册整本打印](#多页手册整本打印)。

**预览阅读站：** 构建完成后，双击 `dist/reading-site/index.html`，即可通过 `file://` 离线阅读和搜索，无需服务器或联网。下面的本机 HTTP 预览仅为可选方式：

```sh
python -m http.server 8000 --bind 127.0.0.1 --directory dist/reading-site
```

然后访问 `http://127.0.0.1:8000/`；按 `Ctrl+C` 停止服务。直接打开 HTML 或使用本机预览都不需要部署到服务器。

离线阅读站中的代码示例旁提供“复制”按钮；复制成功时按钮显示“已复制”。如果浏览器限制剪贴板操作，请直接选中代码块内容：Windows/Linux 使用 `Ctrl+C`，macOS 使用 `Command+C`。

**使用本地搜索：** 在页面顶部搜索框输入中文或英文的标题、正文关键词或短语；示例文档可搜索“步骤是否连贯”。每条结果展示可辨认的所属页面标题和命中摘要，点击即可跳转到对应文档的命中段落，而不只是筛选文件名。搜索在本地浏览器中完成，不会访问网络，也不依赖云搜索或后端服务。修改源 Markdown 后，重新运行构建命令即可更新站点；交付或分享时复制整个 `dist/reading-site/` 目录，不要只复制首页。

**试用中文手册：** [小型中文示例](examples/offline_handbook_search/index.md) 包含带空格的中文文件名、跨文档章节链接和本地流程图，可复制整个 `examples/offline_handbook_search/` 目录后修改。在仓库根目录运行：

```sh
doc-forge site build examples/offline_handbook_search --out dist/offline-handbook-search --title 中文阅读手册
```

直接打开 `dist/offline-handbook-search/index.html`，输入 `离线检索`，应看到“入门指南”的“本地阅读”“交付同事”及“运维手册”的“故障排查”三个章节结果。也可搜索正文词组 `中文词组无需联网` 或 `移动目录后仍可搜索`，检查摘要，再点击结果定位到对应章节。复制整个输出目录到其它位置后，从新位置重新打开首页重复检查。

按下方[离线站点打包](#离线站点打包)一节准备 Playwright 与已安装的本地 Chromium 后，可运行专门的中文手册复验；脚本不下载浏览器：

```sh
python scripts/smoke_offline_handbook_search.py
```

`build`、`html-site`、`site build` 和 `publish --format html` 已提供站点或手册目录导出；其中 `html-site` 也接受单篇 Markdown，但生成的仍是需要完整保留资源的站点目录。要只发送一个自包含 HTML，请使用上方的 `html` 命令。

#### 多页手册整本打印

用 `site build` 生成离线阅读站，或用 `html --bundle` 导出多篇 Markdown 时，都会同步在输出根目录生成整本打印页，通常名为 `print.html`。阅读站已有文档、附件或目录占用该名称时，会按确定顺序自动采用首个可用的 `print-N.html`（从 `print-2.html` 开始）；请从阅读页的“打印整本手册”入口进入，不要假定文件名固定。阅读站的打印章节顺序与文件导航一致，多篇文档包则沿用命令行输入顺序；打印页合并全部章节，保留标题目录、正文、本地图片、表格和代码。

先双击输出目录中的 `index.html`，从首页或任一章节导航点击“打印整本手册”。在打开的整本打印页中检查目录和正文，再按 `Ctrl+P`（macOS：`Command+P`），选择打印机或“另存为 PDF”，即可一次打印整本手册。PDF 由浏览器生成，不需要额外的 PDF 服务；接收者也无需安装 Python、Doc Forge 或验收依赖。

交付时保留整个输出目录及其相对位置，不要只复制 `index.html` 或整本打印页。将文档包移动到其它目录后，仍可通过 `file://` 打开首页、阅读各章和打印整本手册，无需启动服务器或联网。原有[目录生成可打印单页手册](#目录生成可打印单页手册)入口保持不变；只想交付一个自包含 HTML 时，仍使用不带 `--bundle` 的 `html` 命令。

按[开发与测试](#开发与测试)准备测试依赖和 Playwright Chromium 后，在仓库根目录运行整本打印验收：

```sh
python scripts/smoke_whole_handbook_print.py
```

验收默认将产物保存在 `$TMPDIR/whole-handbook-print`（未设置 `TMPDIR` 时使用系统临时目录），也可附加 `--output-dir "$TMPDIR/whole-handbook-print-2"` 指定其他临时目录。输出目录必须尚不存在；重复验收请改用新目录，以免混用旧证据。

验收复用已有浏览器缓存，不会自行下载浏览器；它验证两类多页导出及移动文档包后的离线整本打印，并保存页面、PDF、截图和 JSON 验证记录。CI 会运行同一脚本，并将完整产物目录及命令输出日志上传为“整本手册打印完整验证记录”，供下载复查。生成的 PDF、截图等验收产物无需提交到仓库。

### 离线站点打包

如果希望交付单个文件，可在生成站点后使用 `site bundle`。打包会复用已有站点，不会重新读取或构建 Markdown；默认按 `.zip` 后缀生成 ZIP，其他输出路径生成目录副本。

```sh
doc-forge site build examples/reading_site --out dist/reading-site
doc-forge site bundle dist/reading-site --out dist/reading-site.zip
python -m zipfile -e dist/reading-site.zip dist/解压阅读站
```

将 ZIP 发给接收者后，完整解压到任意目录，再双击解压目录中的 `index.html`（上述示例为 `dist/解压阅读站/index.html`），通过 `file://` 即可搜索中英文标题和正文、查看命中摘要并跳转到对应段落。页面、中文路径、样式、本地图片和搜索索引都保留为相对文件，不需要安装 Doc Forge、启动服务器或联网。外部链接保持原样，打包不会下载网络资源；离线交付时请将必需的远程图片等资源改为本地引用并重新构建。

也可以生成可直接浏览的目录副本，分享时保留整个目录结构：

```sh
doc-forge site bundle dist/reading-site --out dist/reading-site-copy
```

**离线搜索实跑验证：** 安装并激活环境后，先用 `uv sync --extra test --locked --no-editable` 安装测试依赖；使用 pip 的环境也可用 `python -m pip install playwright` 安装 Playwright Python 包。复验会复用已安装的 Chromium；可通过 `PLAYWRIGHT_BROWSERS_PATH` 指向已有浏览器缓存。如果尚未准备浏览器，一般用户可在允许联网的准备阶段运行 `python -m playwright install chromium`，但验证脚本本身不会安装或下载浏览器。在仓库根目录运行：

```sh
python scripts/smoke_offline_search.py
```

脚本通过正式 `site build`、`site bundle` 命令构建、打包并解压站点，在禁止联网的浏览器中通过 `file://` 验证中英文标题与正文搜索、页面标题、命中摘要及段落跳转。运行记录和截图保存在 `$TMPDIR/doc-forge-offline-search-*`，未设置 `TMPDIR` 时使用系统临时目录；终端会打印实际位置。站点接收者无需安装这些开发验证依赖。

输出目标必须位于输入站点之外，且不能已存在。打包命令会在写出前检查首页、搜索索引所列页面、HTML/CSS 中引用的本地资源和页面锚点，并在生成后重新核验文件清单与内容。若提示缺少页面或资源，请先确认构建完整、源 Markdown 引用的图片和附件存在，再运行 `site build` 重新生成站点；若提示 `file:` 或非相对链接，请改为站内相对路径；输出目标已存在时请换一个新路径，避免误覆盖。打包失败不会生成不完整的目标 ZIP 或目录。

**常见失败处理：** `site bundle` 只校验并打包已有站点，不会自动重新构建。若提示站点包含符号链接，请移除相关链接后重新运行 `site build`。若缺少首页 `index.html` 或必要静态文件，或搜索索引格式无效、无法解析、没有可用页面，请重新构建站点。若提示搜索索引章节或站内链接的锚点不存在，请检查源 Markdown 中的标题和链接目标，修正后重新构建。

构建时若提示目录中没有 Markdown 文档，请确认源目录中至少有一个 `.md`、`.markdown` 或 `.mdown` 文件。若提示文档输出路径冲突，说明多个文档将生成同一 HTML 路径（例如同一目录下的 `guide.md` 和 `guide.markdown`）；请重命名其中一个或调整目录结构，使生成路径唯一后重试。

### Front Matter 目录

也可以一键生成 Front Matter 目录：

```sh
doc-forge catalog examples/frontmatter_catalog --out dist/frontmatter-catalog.html
```

打开生成的 HTML，即可离线搜索关键词、按标签筛选；点击条目链接可打开对应的原 Markdown。源目录与输出 HTML 的相对位置会影响这些链接，请在移动或分享文件时一并保留正确的相对位置。

### 离线交付 ZIP

需要保留 Markdown 原文和图片时，安装后在仓库根目录运行以下示例。目前仅支持具备 POSIX 目录描述符能力的平台。`--root` 必须显式指定；输入文档路径相对于该根目录，图片路径相对于引用它的文档解析。`--out` 指定交付 ZIP 的路径，示例将产物和解压目录都放在临时目录中：

```sh
demo_dir="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-bundle.XXXXXX")"
doc-forge offline-bundle 离线交付指南.md \
  --root examples/offline_html --out "$demo_dir/离线交付资料.zip" --dry-run
doc-forge offline-bundle 离线交付指南.md \
  --root examples/offline_html --out "$demo_dir/离线交付资料.zip"
python -m zipfile -e "$demo_dir/离线交付资料.zip" "$demo_dir/解压阅读"
printf '请用 Markdown 阅读器打开：%s\n' "$demo_dir/解压阅读/离线交付指南.md"
```

命令先显示所选文档、实际引用图片的资源清单及外部链接报告；`--dry-run` 只检查和报告，不创建 ZIP。示例中的 ZIP 保留 `离线交付指南.md` 与 `assets/交付流程.svg` 的相对位置，文档按原始字节保存，不改写正文或链接。多篇文档需要在命令中逐个列出，例如 `doc-forge offline-bundle 文档.md 章节/安装.md --root 文档目录 --out 交付.zip`。

- **只收集所选内容：** 不扫描整个根目录，不递归收集正文链接中的其他 Markdown 或附件；未选择的文档和附件链接在解压后可能不可用。
- **缺失和越界会阻断：** 引用的本地图片缺失，或文档、图片实际路径越出根目录时，不生成 ZIP。根内符号链接仅在目标仍位于根内时可用，按引用路径作为普通文件归档。
- **图片语法限制：** 暂不支持 HTML `srcset` 图片引用；文档包含此类引用时会阻断导出。
- **外部资源不打包：** 外部网址和远程图片只列入报告，不联网下载，也不加入 ZIP；接收方离线时无法访问它们。
- **避免覆盖源文件：** 不能将根目录内已存在的文件用作 ZIP 输出覆盖目标。
- **完整解压后阅读：** ZIP 只包含所选文档和图片，不附清单文件或 HTML 阅读页。保留解压后的目录层级，用支持本地图片的 Markdown 阅读器打开文档；接收方无需安装 Doc Forge，但需要自行准备阅读器。若需要浏览器直接阅读或全文搜索，请使用上方的 HTML 或离线阅读站命令。

### Markdown 导航页

使用目录模式的 `toc` 递归读取文档目录中的 Markdown 文件，并按子目录层级生成可继续编辑的导航页。每个条目优先使用正文中的首个一级标题；没有一级标题时回退到文件名。链接以输出文件所在位置为基准，指向相应 Markdown 文件，并带上可用的标题锚点。重复运行会更新带有 Doc Forge 标记的导航页；若目标文件不是由 Doc Forge 生成的导航页，则拒绝覆盖。扫描警告会注明相关源文件及行号（可定位时），便于直接检查问题位置。

从仓库根目录为示例手册生成导航页：

```sh
doc-forge toc --input-dir examples/handbook --output examples/handbook-navigation.md
cat examples/handbook-navigation.md

# 也可使用 Python 模块入口；参数与命令行入口相同。
python -m doc_forge toc --input-dir examples/handbook --output .tmp/handbook-navigation.md
```

示例输出见[手册导航页](examples/handbook-navigation.md)。输出文件可放在扫描目录内或目录外；链接会根据导航页的位置调整，扫描时也会排除输出文件本身。安全重复运行只更新带有 Doc Forge 标记的导航页，不会覆盖其他 Markdown 文件。要生成可搜索的离线阅读站可使用 `site build`；根据 Front Matter 字段生成 HTML 元数据目录可使用 `catalog`。

安装依赖后，可从仓库根目录运行导航功能的端到端冒烟检查：

```sh
python scripts/smoke_toc.py
```

旧命令 `doc-forge nav-index 文档目录 --out 导航.md` 仍可用于兼容已有脚本；新项目建议使用上面的 `toc --input-dir … --output …` 形式。

### 同步 Markdown 代码片段

标记代码围栏后，可从仓库根目录检查示例是否与源文件一致。标记中的 `path` 相对于 Markdown 文件所在目录；`--check` 只检查并报告差异，不会改动文件，`--write` 才会将源文件内容写入代码围栏：

```sh
uv run doc-forge sync-snippets examples/code-snippets/README.md --check
uv run doc-forge sync-snippets examples/code-snippets/README.md --write
```

完成安装后，也可在干净环境中从仓库根目录运行端到端冒烟验证。脚本会调用 `PATH` 中已安装的真实 `doc-forge` 命令，并在临时目录验证差异检查、默认预览、写入更新及源文件与同步代码的运行结果：

```sh
python3 scripts/smoke_sync_snippets.py
```

示例中的 Python 文件也可独立运行：

```sh
python3 examples/code-snippets/src/quote_total.py
```

预期输出：`含税合计：39.75 元`。完整的标记写法和操作说明见[代码片段同步示例](examples/code-snippets/README.md)。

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
| 将单篇 Markdown 导出为自包含的离线 HTML 文件 | `doc-forge html 文档.md --out 文档.html` |
| 将多篇 Markdown 按输入顺序合并为一个离线 HTML 文件 | `doc-forge html 序言.md 第一章.md --out 手册.html` |
| 将文档目录导出为可离线阅读、通过浏览器打印的单页手册 | `doc-forge html 文档目录 --out 手册.html --title "客户培训手册"` |
| 检查 Markdown 图片是否缺少替代文本 | `doc-forge image-alt-check 文档目录` |
| 将长文导出为带可点击标题目录的离线 HTML | `doc-forge html 长文.md --toc --out 长文.html` |
| 将 Markdown 集合导出为带目录导航的静态站点 | `doc-forge site-export 文档目录 --out 站点目录` |
| 构建可搜索的离线阅读站 | `doc-forge site build 文档目录 --out 输出目录` |
| 将已生成的离线阅读站打包为目录或 ZIP | `doc-forge site bundle 站点目录 --out 输出目录或.zip` |
| 打包所选 Markdown 原文及实际引用的本地图片 | `doc-forge offline-bundle 文档.md --root 文档目录 --out 交付.zip` |
| 从 Markdown 文档目录生成层级导航页 | `doc-forge toc --input-dir 文档目录 --output 导航.md` |
| 检查没有被其他文档引用的 Markdown 页面 | `doc-forge orphan-pages <文档目录> [--out 报告.md]` |
| 生成可搜索、可按标签筛选的 Front Matter HTML 目录 | `doc-forge catalog 文档目录 --out 输出.html` |
| 生成 Markdown 术语表并链接原始来源 | `doc-forge glossary 文档目录 --terms-file 术语.txt --out 术语表.md` |
| 检查 Markdown 代码片段是否与源文件一致（`--write` 写入更新） | `doc-forge sync-snippets 文档.md --check` |
| 从 Markdown 标题生成可点击目录 | `doc-forge toc 长文.md` |
| 逐段比较两份本地 Markdown、TXT 或 DOCX 文档 | `doc-forge document-diff 旧稿.md 新稿.md --out 差异报告.md` |
| 按显式输入顺序汇编多篇 Markdown，预览章节顺序后确认生成 | `doc-forge assemble 序言.md 第一章.md 第二章.md --out 完整手册.md` |
| 列出长文的章节标题与唯一选择 ID | `doc-forge extract-sections 长文.md --list` |
| 将选中的一个或多个章节导出为一份 Markdown | `doc-forge extract-sections 长文.md --section 章节ID --section 另一章节ID --out 节选.md` |
| 按指定标题层级拆分 Markdown 长文并生成章节目录 | `doc-forge split-chapters 长文.md --out 输出目录 --level 2` |
| 预览标题重命名和锚点链接更新（`--apply` 写入） | `doc-forge rename-heading 文档.md 旧标题 新标题 --root 文档目录` |
| 构建手册并启动本机预览 | `doc-forge build 文档目录 --out 输出目录 --serve` |
| 导出离线幻灯片 | `doc-forge slides 讲稿.md --out 输出目录` |
| 生成可勾选的操作手册 | `doc-forge checklist-handbook 清单.md --out 输出目录` |
| 预览 Markdown 文件迁移 | `doc-forge move-doc 原文件.md 目标文件.md --root 文档目录` |
| 导出 Word 文档 | `doc-forge docx 文档.md --out 文档.docx` |
| 批量导出目录中的 Word 文档 | `doc-forge docx-batch <输入目录> --out <输出目录>` |
| 将目录中的 Markdown 批量导出为 DOCX、HTML、PDF 或 EPUB | `doc-forge convert-batch <输入目录> --format {docx,html,pdf,epub} --out <输出目录>` |
| 导出 EPUB 电子书 | `doc-forge 电子书 文档目录 --output 文档.epub` |
| 批量生成个性化文档 | `doc-forge merge 模板.md 名单.csv --name-field 姓名 --out 输出目录` |
| 导出 Markdown 表格 | `doc-forge table-export 文档目录 --out csv目录` |
| 离线检查文档链接 | `doc-forge check-links 文档目录` |
| 检查链接并导出 Markdown 报告 | `doc-forge link-audit 文档目录 --format markdown --output 报告.md` |
| 检查 HTTP(S) 网页链接（需要联网） | `doc-forge link-audit 文档目录 --check-web` |
| 检查标题层级、重复标题与潜在锚点冲突 | `doc-forge heading-audit <Markdown文件或文档目录> [--out 报告.md]` |

### 本地文档逐段比较

`doc-forge document-diff` 按段落比较两份本地文档，支持 Markdown（`.md`、`.markdown`）、UTF-8 TXT 和 DOCX。终端报告区分新增、删除和修改的段落，并列出相应的旧稿或新稿来源；指定 `--out` 后会额外将差异写入 Markdown 报告：

```sh
doc-forge document-diff 旧稿.md 新稿.md --out 差异报告.md
```

如果两份文档内容相同，命令会明确提示没有差异；输入文件不存在、无法读取或格式不受支持时，会显示明确错误，而不会生成误导性的比较结果。可用专用测试和真实 CLI 冒烟脚本快速验证：

```sh
uv run pytest tests/test_document_diff.py
uv run python scripts/smoke_document_diff.py
```

### 导出为 Word 文档

`doc-forge docx` 将单个 UTF-8 Markdown 文件转换为可继续编辑的 `.docx` 文件。输入路径是 Markdown 文件，`-o`、`--out` 或 `--output` 必须指定输出文件路径；输出目录不存在时会自动创建。安装并激活环境后，一条命令即可导出：

```sh
doc-forge docx 输入.md --output 输出.docx
```

生成的 Word 文档保留可编辑的标题、正文、编号列表、项目列表和表格；外部超链接保留为可点击链接，代码块是带等宽字体和浅色背景的可修改文本，而不是截图。

要使用仓库中的完整样稿并添加目录、页眉，可在仓库根目录运行：

```sh
doc-forge docx examples/docx_export/示例.md \
  -o dist/项目交接说明.docx \
  --title "项目交接说明" \
  --toc \
  --header "Doc Forge 文档工坊"
```

`--title` 设置文档属性标题和默认页眉，未指定时使用 Markdown 的首个一级标题或文件名；`--toc` 在正文前添加可更新的目录；`--header` 可指定页眉文字。本地图片路径相对于输入 Markdown 文件解析并嵌入文档；SVG 图片请先转换为 PNG，远程图片请先下载到本地。查看全部选项可运行 `doc-forge docx --help`。完整样稿和检查方法见 [Word 导出示例与说明](examples/docx_export/README.md)。

安装并激活环境后，可在仓库根目录一键验证 Markdown 到 DOCX 的导出：

```sh
python scripts/smoke_markdown_docx_export.py
```

脚本在临时目录通过真实命令行验证标题、列表、超链接、代码块及中文错误提示，完成后自动清理，不改动源文件。

需要批量导出时，可递归扫描输入目录中的 `.md` 和 `.markdown` 文件（扩展名不区分大小写），将每篇文档分别转换为 DOCX。必须通过 `--out` 指定输出目录，也可使用 `-o` 或 `--output`：

```sh
doc-forge docx-batch <输入目录> --out <输出目录>
```

输出目录会自动创建，并保留源文件相对于输入目录的子目录结构，仅将扩展名替换为 `.docx`。终端分别列出成功输出的相对路径、失败源文件的相对路径及原因，最后显示成功和失败总数。单个文件失败不会中断其他转换；有文件失败时返回 `1`，全部成功或未找到 Markdown 文件时返回 `0`；参数或输入目录错误返回 `2`。

### 多格式批量转换

`doc-forge convert-batch` 递归查找输入目录中的 `.md`、`.markdown` 和 `.mdown` 文件，并将每篇文档分别导出为 DOCX、HTML、PDF 或 EPUB。必须通过 `--format` 选择一种格式，并通过 `--out` 指定输出目录；输出会保留源文件相对于输入目录的子目录结构，并按所选格式替换文件扩展名。以下示例分别批量导出为 DOCX 和 HTML：

```sh
doc-forge convert-batch examples/handbook --format docx --out dist/handbook-docx
doc-forge convert-batch examples/handbook --format html --out dist/handbook-html
```

命令会逐文件显示生成的目标路径；转换失败时会显示源文件和失败原因，并继续处理其他 Markdown 文件。输入目录中的其他文档文件（如已有的 `reference.docx`）也会作为不支持的文件报告，不会阻止 Markdown 转换。比如目录同时包含 `guide.md` 和 `reference.docx` 时，`guide.md` 仍会导出成功，但 `reference.docx` 会列为失败，因此命令返回 `1`。最后会汇总成功与失败数量；PDF 或 EPUB 导出产生的提示也会按源文件显示。只要有转换失败或不支持的文件，命令返回 `1`；没有任何待处理文件或全部处理成功时返回 `0`。导出 PDF 还需要安装上方[安装说明](#安装)中列出的 WeasyPrint 系统渲染库和简体中文字体。

### 链接检查

发布前可使用 `link-audit` 检查单篇 Markdown，或递归扫描整个目录中的 `.md`、`.markdown` 和 `.mdown` 文件。命令检查相对文件路径、当前页标题锚点和跨文档标题锚点，并用 `源文件:行号` 定位失效目标及原因，不会修改源文档。

```sh
doc-forge link-audit docs/guide.md
doc-forge link-audit docs/
```

命令默认离线，跳过外部 URL，不会发送网络请求。只有显式添加 `--check-web` 才会检查 HTTP(S) 网页链接。旧参数 `--skip-web` 与默认行为相同。

- `terminal`（默认）和 `markdown` 只列出失效项。Markdown 表格包含源文件、行号、链接文本、目标、状态和原因。`--format html` 和 `--format json` 列出所有已检查的链接，加 `--only-failed` 可只保留失效项。
- 默认输出到终端。`--output 文件路径` 将报告写入单独的文件。旧用法 `--report 报告.md` 可同时显示终端结果并导出 Markdown，与 `--output` 不能同时使用。
- 没有失效链接时返回 `0`，有失效链接时返回 `1` 并照常生成报告，参数或执行错误时返回 `2`。

在仓库根目录运行演示脚本，可自动检查示例文档、修复临时副本并复查。脚本验证两次检查均符合预期后返回 `0`。 [链接审计示例](examples/link_audit/README.md)

```sh
uv run python examples/link_audit/smoke.py
```

也可在已激活的虚拟环境中运行以下冒烟脚本，用临时真实文档验证文件和目录检查、失效行号、离线行为与修复前后的退出码，结束后自动清理临时文档。

```sh
python scripts/smoke_link_audit.py
python scripts/smoke_markdown_link_check.py
```

### 标题检查

命令形式为 `doc-forge heading-audit <Markdown文件或文档目录> [--out 报告.md]`。传入单个 Markdown 文件时只检查该文件，传入目录时递归检查其中的 `.md`、`.markdown` 和 `.mdown` 文件。检查不会修改源文档，每项结果都包含相对文件路径和从 1 开始的行号。

检查项目包括以下三类标题问题：

- 标题层级跳级：当前标题比紧接着的前一个标题深两级或更多级。例如从 `#` 直接进入 `###` 会报告跳级。
- 重复标题：同一篇文档中相同标题出现多次时报告全部出现行号。
- 潜在锚点冲突：不同标题生成相同的基础锚点时报告冲突。基础锚点沿用 Doc Forge 阅读站的标题锚点规则，比较的是添加 `-1`、`-2` 等重复序号前的结果。

默认结果显示在终端。指定 `--out` 会将同样的结果写入 Markdown 报告。没有发现问题时返回 `0`，发现问题时返回 `1`（仍会生成报告），参数或执行错误返回 `2`。

仓库中的[标题检查示例](examples/heading_audit/README.md)提供一份层级正常的文档和两份故意包含跳级、重复标题的文档。可以先检查整个示例目录，再单独检查正常文件：

```sh
if uv run doc-forge heading-audit examples/heading_audit; then
  status=0
else
  status=$?
fi
printf '目录检查退出码：%s（样例包含问题，预期为 1）\n' "$status"

uv run doc-forge heading-audit examples/heading_audit/正常.md
```

也可以将单个问题文件的报告写入临时路径：

```sh
uv run doc-forge heading-audit examples/heading_audit/重复.md \
  --out "${TMPDIR:-/tmp}/标题检查报告.md"
```

在仓库根目录运行 `uv run python scripts/smoke_heading_audit.py`，可通过临时夹具验证文件和目录检查、报告内容与退出码。现有的 `scripts/smoke_duplicate_headings.py` 继续覆盖旧的重复标题与锚点冲突入口。

### 孤立页面检查

命令形式为 `doc-forge orphan-pages <文档目录> [--out 报告.md]`。`orphan-pages` 递归扫描文档目录中的 Markdown 页面，并检查目录内其他 Markdown 文档是否通过本地链接指向它们。没有被其他页面链接引用的文档会列为孤立页面；被至少一篇文档链接到的页面视为已引用。默认结果显示在终端；指定 `--out` 会将检查结果保存为 Markdown 报告。

下面的示例会在临时目录创建两篇互相引用的文档和一篇孤立文档，分别查看终端结果和 Markdown 报告：

```sh
demo_root="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-orphan-pages.XXXXXX")"
docs="$demo_root/文档"
mkdir -p "$docs"
cat > "$docs/开始.md" <<'EOF'
# 开始

继续阅读[进阶说明](进阶.md)。
EOF
cat > "$docs/进阶.md" <<'EOF'
# 进阶说明

返回[开始](开始.md)。
EOF
cat > "$docs/未链接页面.md" <<'EOF'
# 未链接页面

这篇文档没有被其他页面链接。
EOF

doc-forge orphan-pages "$docs"
doc-forge orphan-pages "$docs" --out "$demo_root/孤立页面报告.md"
cat "$demo_root/孤立页面报告.md"
```

检查全部命令和参数：

```sh
doc-forge --help
doc-forge 命令 --help
```

例如，`doc-forge pdf 文档.md --out 文档.pdf` 可将单篇 Markdown 导出为带目录书签的 PDF；`doc-forge publish 文档目录 --format all --out 发布文件` 可一次生成 HTML、PDF 和 EPUB。PDF 需要上方提到的系统渲染依赖。

### Markdown 标题目录

`toc` 对单篇 Markdown 文件按标题层级生成可点击锚点，默认包含 1–3 级标题；要为整个目录生成导航页，请使用上一节中的 `--input-dir` 和 `--output`。单篇模式省略写入选项时只在终端预览，不会改动原文；`--out` 将目录写入明确指定的新 Markdown 文件，并使用相对链接跳回输入文档；`--in-place` 则在原文标题后插入目录。重复执行 `--in-place` 会更新 Doc Forge 管理的目录区块，不会重复添加。可用 `--max-depth 1` 至 `--max-depth 6` 调整标题目录层级。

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

### 按顺序汇编交付手册

`assemble` 将显式列出的多篇 UTF-8 Markdown 汇成一份带章节目录的 Markdown 手册，保留源文档内容，不改动源文件。**章节严格按命令行中的输入顺序排列**，不会扫描目录或按文件名重新排序；请逐一列出要纳入手册的文件，不依赖通配符决定阅读顺序。`--out` 指定输出 Markdown 文件，而不是站点目录。

默认先显示“章节顺序预览”，再请求确认；核对顺序和输出位置后，输入 `是`、`y` 或 `yes` 才会生成手册，直接回车则取消。`--yes` 跳过交互确认，但仍显示章节顺序，适合已核对输入的重复执行。可用 `doc-forge assemble --help` 查看中文参数说明。

在仓库根目录复制示例到临时目录，再按接班、交班的顺序汇编：

```sh
demo_dir="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-assemble.XXXXXX")"
cp -R examples/assemble-handbook/文档/. "$demo_dir/文档"

# 先检查显示的章节顺序，再输入“是”确认生成。
doc-forge assemble \
  "$demo_dir/文档/01-接班准备.md" \
  "$demo_dir/文档/02-交班恢复.md" \
  --out "$demo_dir/文档/汇编手册.md"
```

确认顺序后，后续执行可在同一命令末尾加上 `--yes`。生成的 `汇编手册.md` 含有可点击的章节目录；输入文档之间的链接会改为手册内的锚点链接。合并后同名标题按整份手册的出现顺序分配唯一锚点，必要时添加 `-1`、`-2` 等后缀，并同步调整原有的文内、跨文档标题链接。例如两章都有“检查清单”时，第二章会使用 `#检查清单-1`，不会错误跳到第一章。

**汇编不等于打包附件。** 本地图片和未列为输入的附件仍是独立文件，不会复制或内嵌到 Markdown 中；其相对路径会按输出文件的位置调整，外部网址保持不变。上面的输出与示例素材位于同一目录，交付时应一并复制整个 `$demo_dir/文档/`，保留 `服务台示意图.svg` 和未参与汇编的 `轮值联络表.txt`。若将输出放到其他目录，仅发送生成的 Markdown 不能保证图片和附件仍可访问；应一并整理资源并检查相对链接。需要单文件离线阅读时，可另用 `doc-forge html` 导出，注意图片可内嵌，普通附件仍需另行交付。

完整素材与交付说明见[手册汇编示例](examples/assemble-handbook/README.md)。这与 `split-chapters` 的方向相反：`assemble` 按明确顺序把多篇文档汇成一篇，`split-chapters` 则按标题层级把一篇长文拆成多篇。

### Markdown 章节提取

`extract-sections` 从一篇 UTF-8 Markdown 长文中提取所需章节，生成一份新的 Markdown，原文保持不变。默认或加 `--list` 只列出章节标题和唯一选择 ID，不写入文件；选中章节时使用 `--section ID`，并用 `--out` 明确指定输出文件。重复 `--section` 可将多章导出到同一份文档。

完成[安装](#安装)后，在仓库根目录依次运行以下命令。示例先复制到临时目录，输入、图片和附件均不会改动仓库中的样稿：

```sh
demo_dir="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-extract.XXXXXX")"
cp -R examples/section_extract "$demo_dir/输入"
source_file="$demo_dir/输入/社区活动室值班交接手册.md"

doc-forge extract-sections "$source_file"
doc-forge extract-sections "$source_file" --list

doc-forge extract-sections "$source_file" \
  --section "开班准备" --out "$demo_dir/开班准备.md"

doc-forge extract-sections "$source_file" \
  --section "开班准备" --section "核对清单-1" \
  --out "$demo_dir/两段交接指引.md"

cat "$demo_dir/两段交接指引.md"
```

请复制列表中的 ID，而不是仅凭标题猜测。ID 按源文档的全部标题分配：样稿中的两处“核对清单”分别为 `核对清单` 与 `核对清单-1`，后者可单独选中交班阶段的清单；代码围栏中的伪标题不会出现在列表中。选择 ID 不等于输出锚点：只提取第二处清单时，输出中只有一个同名标题，其锚点变为 `#核对清单`，指向已选标题的链接会同步调整。

选择父章节会包含它的所有子章节，到下一个同级或更高级标题前结束；同时选择父章和其中的子章不会重复导出。多个选择始终按原文顺序排列，不按参数顺序重排。`--out` 必须是新的输出文件，已有文件不会被覆盖；如需重新生成，请先改用新路径。`extract-sections` 只导出选中的内容到一份文件；若要按层级把整篇长文拆成多份并生成目录，请使用下一节的 `split-chapters`。

导出会复制所选内容引用的本地图片到输出旁的专属资源目录，并调整 Markdown 中的图片路径。指向其他本地文件的相对链接按输出位置重新计算，附件本身不会复制；指向未选章节的文内链接会改为链接回源文档，并给出具体的中文警告，说明这些目标无法仅靠节选独立访问。样稿中的这类警告是预期结果，不代表导出失败。分享时请保留输出资源目录；若接收方还需要打开未选章节或附件，也要一并整理源文档和相应附件，不能只发送节选 Markdown。完整样稿与单独选择重名章节的命令见[章节提取示例](examples/section_extract/README.md)。

### Markdown 长文拆分

`split-chapters` 按选定的标题层级将单篇 Markdown 拆成多个章节文件，并在输出目录生成 `chapters/` 章节目录和 `index.md` 目录页。`--level 2` 表示以二级标题（`##`）为章节边界；先运行预览，检查章节划分和目录，再明确添加 `--apply` 写出结果。预览不会改动源文档或生成文件。

在仓库根目录复制示例到临时目录，预览后再应用：

```sh
demo_dir="$(mktemp -d)"
cp -R examples/split-chapters/输入/. "$demo_dir/输入"

# 按二级标题预览拆分计划，不写入文件。
doc-forge split-chapters "$demo_dir/输入/北岸巡护指南.md" --out "$demo_dir/拆分结果" --level 2

# 确认章节划分后，明确加 --apply 生成章节文件和目录页。
doc-forge split-chapters "$demo_dir/输入/北岸巡护指南.md" --out "$demo_dir/拆分结果" --level 2 --apply
```

输出目录中的 `chapters/` 保存拆分后的 Markdown 章节，`index.md` 汇总章节链接。示例包含重名标题、跨章节锚点引用、本地图片和代码围栏中的伪标题，可用来检查拆分后内容与资源是否保留。完整样稿见[Markdown 长文拆分示例](examples/split-chapters/README.md)。

这与 `move-doc` 不同：`split-chapters` 把一篇文档拆成多篇并生成目录，源文档保留不动；`move-doc` 迁移已有的一篇 Markdown 文件，并更新指向它的项目内链接，不会把文档拆章。

### Markdown 标题重命名

`rename-heading` 重命名 Markdown 标题，并更新项目内指向该标题的本地锚点链接。默认仅预览，只有显式添加 `--apply` 才会写入文件。相对文档路径以 `--root` 为基准，默认根目录为当前目录。预览会列出标题行、锚点和文件差异，遇到无法确认归属的链接时会显示警告，请先核对再应用。用 `--line` 可选择重名标题所在的行。

安装后，在仓库根目录将示例复制到临时目录，再预览第 11 行第二个“检查清单”的重命名计划。

```sh
demo_root="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-rename-demo.XXXXXX")"
cp -R examples/rename-heading/. "$demo_root"
doc-forge rename-heading "离线交付手册.md" "检查清单" "归档清单" --root "$demo_root" --line 11
```

预览只显示修改计划，不改动临时副本或仓库示例。确认变更后，在同一终端添加 `--apply` 写入临时副本，再运行默认离线的链接审计。

```sh
doc-forge rename-heading "离线交付手册.md" "检查清单" "归档清单" --root "$demo_root" --line 11 --apply
doc-forge link-audit "$demo_root"
```

应用后，第二个“检查清单”变为“归档清单”，指向它的文内和跨文件链接更新为 `#归档清单`；第一个同名标题保持不变。链接审计通过时返回 `0`。每次重新体验时请创建新的临时副本。 [Markdown 标题重命名示例](examples/rename-heading/README.md)

冷启动验证会记录预览前后的快照、实际修改和链接审计结果，并将运行结果保存在 `$TMPDIR/doc-forge-heading-rename/verification.log`。CI 将 runner 临时目录中的 `doc-forge-heading-rename/verification.log` 上传为“标题重命名完整验证记录”。 [冷启动冒烟验证](#冷启动冒烟验证)

### Markdown 文件迁移

`move-doc` 默认只预览，不改动文件或目录。先检查迁移计划，再明确加上 `--apply` 执行移动；命令会更新其他文档中指向它的链接，调整它引用的文档和图片的相对路径，并自动执行离线链接检查。之后可单独运行 `link-audit` 复查整个文档目录；该命令默认离线，不访问外部网页。

`--root` 指定文档根目录（默认当前目录）。原文件和目标文件可用相对于该目录的路径，也可用根目录内的绝对路径。目标须写完整的 `.md` 文件名；应用时会创建缺少的父目录。**若目标已存在，命令会报错，不会覆盖文件。**

应用迁移后会立即执行离线链接检查。若检查发现失效链接，命令返回 `1`，但迁移已经完成，不会自动回滚；请按报告修复链接后再次检查。

安装后，在仓库根目录运行以下命令即可一键验证迁移功能：

```sh
python3 scripts/smoke_move_document.py
```

也可以手动体验。先把示例复制到新的临时目录并预览迁移：

```sh
demo_root="$(mktemp -d)"
cp -R examples/document_move/. "$demo_root"
doc-forge move-doc "草稿/旧稿/快速入门.md" "指南/快速入门.md" --root "$demo_root"
```

确认预览后，在同一终端应用迁移并复查链接：

```sh
doc-forge move-doc "草稿/旧稿/快速入门.md" "指南/快速入门.md" --root "$demo_root" --apply
doc-forge link-audit "$demo_root"
```

应用后，`项目首页.md` 中的入门链接应指向 `指南/快速入门.md#准备清单`，本地图片仍可打开，代码块保持原样。完整布局和预期链接见[Markdown 文件迁移示例](examples/document_move/README.md)。

## 文档与示例

- [单篇离线 HTML 示例与说明](examples/offline_html/README.md)
- [本地图片便携单文件示例](examples/portable_html/README.md)
- [离线阅读站示例](examples/reading_site)
- [离线手册示例](examples/handbook)
- [术语表示例](examples/glossary)
- [Markdown 标题目录示例与用法](examples/heading_index/README.md)
- [Markdown 章节提取示例与用法](examples/section_extract/README.md)
- [Markdown 长文拆分示例与用法](examples/split-chapters/README.md)
- [幻灯片示例与写法](examples/slides_export/README.md)
- [EPUB 示例与说明](examples/epub_export/README.md)
- [Word 导出示例与说明](examples/docx_export/README.md)
- [PDF 导出示例与说明](examples/pdf_export/README.md)
- [表格导出示例与说明](examples/table_export/README.md)
- [操作清单示例与说明](examples/checklist_handbook/README.md)
- [Markdown 文件迁移示例与说明](examples/document_move/README.md)
- [Markdown 代码片段同步示例与说明](examples/code-snippets/README.md)

Markdown 文档中的相对链接和图片会随所选导出方式处理；需要离线交付的素材请保存在源文档目录中。站点构建完成后请整体复制输出目录，以保留页面依赖的样式、脚本、图片和搜索数据。`doc-forge html` 默认内嵌本地图片，只需复制生成的 HTML 文件；使用 `--bundle` 时则须整体复制文档包目录。

## 开发与测试

先按[安装](#安装)一节将虚拟环境和缓存放到 `$TMPDIR`。浏览器与整本打印验收需要 `test` 额外依赖中的 Playwright、PDF 解析库和可用的 Chromium；先安装依赖并激活环境：

```sh
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}"
uv sync --extra test --locked --no-editable
. "$UV_PROJECT_ENVIRONMENT/bin/activate"
```

使用 pip 的环境可改用 `python -m pip install '.[test]'` 安装测试依赖。已有可用的 Playwright Chromium 缓存时无需重复下载；默认缓存目录为 `~/.cache/ms-playwright`，也可将 `PLAYWRIGHT_BROWSERS_PATH` 指向其它共享缓存目录。尚未准备浏览器时，可在允许联网的准备阶段运行一次：

```sh
python -m playwright install chromium
```

Linux 环境若缺少浏览器系统依赖，可改用 `python -m playwright install --with-deps chromium`。完成准备后，以下测试与冒烟脚本只复用已安装的浏览器，不会安装或下载 Chromium：

```sh
uv run pytest
bash scripts/smoke_cli.sh
uv run python scripts/smoke_doc_offline_bundle.py
uv run python scripts/smoke_whole_handbook_print.py
uv build --out-dir "$TMPDIR/dist"
```

已有浏览器缓存位于其他目录时，设置 `PLAYWRIGHT_BROWSERS_PATH` 指向该目录，再运行[断网冒烟验证](#冒烟验证)或测试。没有可用 Chromium 时，部分浏览器测试会跳过，而断网冒烟验证会失败；仅测试套件通过不代表已完成截图验证。完整 CI 还会运行 `scripts/` 和示例目录中的功能冒烟检查，以及构建 Python 包。PDF 导出需要安装上方列出的系统渲染依赖。
