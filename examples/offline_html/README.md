# 单篇离线 HTML 示例

`离线交付指南.md` 是一篇可直接转换的中文文档，包含多级标题、有序和无序列表、代码块、表格、页内链接、本地 SVG 图片及 HTTP(S) 外链。配图位于 `assets/交付流程.svg`，没有脚本或外部资源。

## 一键导出

在仓库根目录完成安装后运行：

```sh
demo_dir="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-html.XXXXXX")"
doc-forge html examples/offline_html/离线交付指南.md --out "$demo_dir/离线交付指南.html"
printf '生成文件：%s\n' "$demo_dir/离线交付指南.html"
```

`--out` 可简写为 `-o`，例如：

```sh
doc-forge html examples/offline_html/离线交付指南.md -o "$demo_dir/离线交付指南.html"
```

使用 uv 管理环境时，可在命令前加 `uv run`。打开终端打印的 HTML 路径即可阅读，也可以在文件管理器中双击该文件。

省略 `--out` 时，在源 Markdown 所在目录生成同名 `.html` 文件；上面的命令明确输出到临时目录，不会在示例目录留下产物。

## 单文件交付边界

- **一个文件导出：** `doc-forge html` 接受一篇或多篇 UTF-8 Markdown，并生成一个自包含的 HTML 文件；多篇输入按命令行顺序合并，须指定输出路径。
- **本地图片内嵌：** 相对图片路径以输入 Markdown 所在目录为基准，转换时读取本地文件并写为 data URI。本例 SVG 也会内嵌，不必随输出复制 `assets/`。
- **不自动联网：** 样式写在 HTML 内，没有 JavaScript、CDN 或外部字体。HTTP(S) 链接保留原地址并附中文联网提示；导出与打开页面都不会自动访问这些地址。
- **网络资源不内嵌：** 导出时不下载网络资源，HTTP(S) 远程图片会显示“外部图片，需联网查看”的占位提示。若要离线查看图片，请先保存到本地再引用。
- **原始 HTML 不执行：** Markdown 中直接书写的 HTML 按文本展示，不会作为页面元素执行。本例的原始 HTML 安全示例可用于检查这一行为。
- **页内链接可跳转：** 点击正文中的“交付检查”链接可跳到对应中文标题；外链在断网时不可用，不属于离线内容。

已有的 `build`、`html-site`、`site build` 和 `publish --format html` 面向站点或手册目录。即使 `html-site` 的输入只有一篇文档，也要保留整个输出目录；`html` 命令可将一篇或多篇 Markdown 导出为一个自包含 HTML 文件。

## 断网验收

1. 导出后断开网络，用浏览器双击打开 HTML 文件。
2. 检查中文标题、列表、表格和代码块，确认“离线交付流程”图片仍可见。
3. 点击“交付检查”页内链接，确认跳转到相应小节。
4. 检查“参考链接”旁的中文外链提示；不点击时不应发起网络请求。
5. 将生成的 HTML 单独复制到另一目录，再次打开，确认图片和样式没有丢失。

也可运行冒烟验证，脚本会调用真实的 `doc-forge` 命令，并在断网的浏览器中检查输出。请先准备好 uv 和 Playwright Chromium。脚本通过 `uv run --no-sync` 使用独立环境，仅用 pip 安装项目无法满足验证要求。在仓库根目录同步测试依赖并运行验证：

```sh
export TMPDIR="${TMPDIR:-/tmp}"
export UV_PROJECT_ENVIRONMENT="$TMPDIR/venv"
export UV_CACHE_DIR="$TMPDIR/uv-cache"
mkdir -p "$TMPDIR"
uv sync --extra test --locked
bash scripts/smoke_offline_html.sh
```

若浏览器缓存不在默认目录，请先设置 `PLAYWRIGHT_BROWSERS_PATH` 指向该目录。找不到浏览器时，脚本会报错并停止，不会自动下载。

生成的 HTML 和截图保存在 `${TMPDIR:-/tmp}/offline-html-smoke/`。脚本不会改动样例源文件，也无需将导出文件提交到仓库。
