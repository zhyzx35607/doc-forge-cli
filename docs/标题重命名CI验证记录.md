# Markdown 标题重命名 CI 验证记录

验证日期：2026-12-13。

## CI 配置与本地全量结果

`.github/workflows/ci.yml` 配置 `push` 触发分支 `main`、`ai/**`，以及目标分支为 `main` 的 `pull_request`；测试作业超时上限为 6 分钟。本地按该工作流的步骤顺序运行完整命令集，总耗时 252 秒（小于 6 分钟）。全量步骤均以退出码 0 结束，`uv run pytest` 为 94 项通过（75.20 秒），`uv build` 成功。

| 工作流步骤 | 退出码 |
| --- | ---: |
| `sudo apt-get update && sudo apt-get install -y fonts-noto-cjk fontconfig libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b poppler-utils` | 0 |
| `uv sync --extra test --locked` | 0 |
| `uv run playwright install --with-deps chromium` | 0 |
| `uv run pytest` | 0（94 项通过，75.20 秒） |
| `uv run python scripts/smoke_rename_heading.py` | 0 |
| `uv run python scripts/smoke_move_document.py` | 0 |
| `uv run python examples/link_audit/smoke.py` | 0 |
| 工作流中的批量 Markdown 表格导出及 CSV 回读断言 | 0 |
| 工作流中的中文 PDF 导出、`pdfinfo`、`pdftotext` 与文本断言 | 0 |
| `uv run python scripts/browser_smoke.py --source examples/handbook --reader-notes` | 0 |
| `uv run python scripts/smoke-reading-site.py` | 0 |
| `uv run python scripts/smoke-api-reference.py` | 0 |
| `uv run python scripts/smoke-glossary.py` | 0 |
| `uv run python examples/openapi_handbook/smoke.py` | 0 |
| `uv run python scripts/smoke-epub-export.py` | 0 |
| `uv run python scripts/smoke-slides.py` | 0 |
| `uv run python scripts/smoke_release_notes.py` | 0 |
| `uv run python scripts/smoke-template-merge.py` | 0 |
| `uv run python examples/checklist_handbook/smoke.py` | 0 |
| `uv build` | 0 |

## 安装验证与标题重命名冒烟

先构建 wheel，再将其安装到 `.tmp/venv`；导入路径确认使用已安装包，而不是仓库源目录。以下命令和退出码均取自安装及冒烟运行记录：

| 命令 | 结果 |
| --- | --- |
| `uv pip install --no-deps --python "$PWD/.tmp/venv/bin/python" "$PWD/dist/doc_forge_cli-0.1.0-py3-none-any.whl"` | 0 |
| `(cd .tmp && ./venv/bin/python -c "import doc_forge; print(doc_forge.__file__)")` | 0；路径为 `.tmp/venv/lib/python3.12/site-packages/doc_forge/__init__.py` |
| `PATH="$PWD/.tmp/venv/bin:$PATH" TMPDIR="$PWD/.tmp" .tmp/venv/bin/python scripts/smoke_rename_heading.py` | 0 |
| `doc-forge rename-heading '离线交付手册.md' '检查清单' '归档清单' --root <临时夹具>/示例 --line 11`（预览） | 0；预览后快照未变 |
| `doc-forge rename-heading '离线交付手册.md' '检查清单' '归档清单' --root <临时夹具>/示例 --line 11 --apply` | 0 |
| `doc-forge link-audit <临时夹具>/示例` | 0；未发现失效链接 |

脚本运行前的相关文件内容：

````markdown
--- 离线交付手册.md ---
# 离线交付手册

本文记录交付准备和发布后的归档步骤。

## 交付准备

### 检查清单

- 检查文档中的中文标题和相对链接。

### 检查清单

- 汇总已交付的文件和版本信息。

本手册的两处检查分别是[准备检查](#检查清单)和[归档检查](#检查清单-1)。

```markdown
### 检查清单

[归档检查示例](离线交付手册.md#检查清单-1)
```
--- 发布说明.md ---
# 交付发布说明

发布前请先完成准备检查，并在发布后执行归档检查：

- [准备检查](离线交付手册.md#检查清单)
- [归档检查](离线交付手册.md#检查清单-1)
````

脚本运行后的相关文件内容：

````markdown
--- 离线交付手册.md ---
# 离线交付手册

本文记录交付准备和发布后的归档步骤。

## 交付准备

### 检查清单

- 检查文档中的中文标题和相对链接。

### 归档清单

- 汇总已交付的文件和版本信息。

本手册的两处检查分别是[准备检查](#检查清单)和[归档检查](#归档清单)。

```markdown
### 检查清单

[归档检查示例](离线交付手册.md#检查清单-1)
```
--- 发布说明.md ---
# 交付发布说明

发布前请先完成准备检查，并在发布后执行归档检查：

- [准备检查](离线交付手册.md#检查清单)
- [归档检查](离线交付手册.md#归档清单)
````

重命名只更新所选标题、文档正文中的对应锚点及跨文件引用；代码块中的标题和链接示例保留原文。原始命令输出保存在本地忽略目录 `.tmp/ci-local.log` 与 `.tmp/install-wheel-smoke.log`，上述结果已摘录到本记录。

## 脱敏与敏感信息扫描

| 检查命令 | 结果 |
| --- | --- |
| 仓库脱敏检查 | 176 个文件；0 个敏感命中、0 个禁用文件 |
| `gitleaks detect --no-git --source .github/workflows --redact --no-banner` | 通过；未发现泄漏 |
| `gitleaks detect --no-git --source docs --redact --no-banner` | 通过；未发现泄漏 |
| `gitleaks detect --source . --redact --no-banner` | 全仓库与提交历史扫描通过；未发现泄漏 |

## 远端状态

本记录仅证明本地工作流命令集全绿；远端 Actions 状态以推送后对应提交的检查结果为准。
