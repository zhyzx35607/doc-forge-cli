# Markdown 链接审计示例

## 一键演示

在仓库根目录运行：

```sh
uv run python examples/link_audit/smoke.py
```

脚本会把 `documents/` 复制到临时目录，检查 4 条链接，修复副本中的 2 条失效链接并复查，不改动原文件。首次检查应发现错误，复查应全部通过；两次结果都符合预期时，**脚本返回 `0`**。

链接检查默认离线，只检查本地文件和锚点。只有加上 `--check-web` 才会访问 HTTP(S) 网页；旧参数 `--skip-web` 与默认行为相同。

## 直接检查并生成报告

下列命令直接检查原始示例。由于 [index.md](documents/index.md) 第 6 行和第 8 行故意写错，**两条检查命令都会返回 `1`**，但仍会生成报告。HTML 和 JSON 默认列出所有已检查的链接，加上 `--only-failed` 可只保留失效项。

```sh
mkdir -p build/link-audit
uv run doc-forge link-audit examples/link_audit/documents \
  --format html --output build/link-audit/report.html
```

用浏览器打开 `build/link-audit/report.html` 查看 4 条链接及检查结果。要把两条失效链接导出为 JSON，运行：

```sh
uv run doc-forge link-audit examples/link_audit/documents \
  --format json --only-failed --output build/link-audit/report.json
```

JSON 数组中的每一项包含 `path`（来源文件）、`line`（行号）、`text`（链接文本）、`url`（链接目标）和 `reason`（通过时为 `null`，失败时为中文原因）。

## 修复并复查

演示脚本保留 `index.md` 第 5 行的有效相对链接和第 7 行的有效锚点，只替换副本中以下两处链接目标：

| 行号 | 失效目标 | 改为 |
| --- | --- | --- |
| 第 6 行 | `guides/missing.md` | `guides/maintenance.md` |
| 第 8 行 | `guides/maintenance.md#不存在的小节` | `guides/maintenance.md#恢复流程` |

对修复后的副本运行 `link-audit`，退出码应为 `0`；使用 `--format json --only-failed` 时，结果应为 `[]`。
