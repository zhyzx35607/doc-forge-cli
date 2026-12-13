# Markdown 链接审计示例

在仓库根目录运行以下命令。`--skip-web` 跳过网络检查，只检查本地文件和锚点。示例中有 4 条链接，其中 2 条故意写错，因此首次运行会生成报告并返回退出码 `1`。

## 生成报告

HTML 和 JSON 默认列出所有已检查的链接。加上 `--only-failed` 可只保留失效链接。

```sh
mkdir -p build/link-audit
uv run doc-forge link-audit examples/link_audit/documents \
  --skip-web --format html --output build/link-audit/report.html
```

用浏览器打开 `build/link-audit/report.html` 查看全部 4 条链接。要把两条失效链接导出为 JSON，运行：

```sh
uv run doc-forge link-audit examples/link_audit/documents \
  --skip-web --format json --only-failed --output build/link-audit/report.json
```

JSON 数组中的每一项包含 `path`（来源文件）、`line`（行号）、`url`（链接目标）和 `reason`（通过时为 `null`，失败时为中文原因）。

## 修复并复查

打开 [documents/index.md](documents/index.md)，只替换链接括号内的目标：

| 行号 | 失效目标 | 改为 |
| --- | --- | --- |
| 第 6 行 | `guides/missing.md` | `guides/maintenance.md` |
| 第 8 行 | `guides/maintenance.md#不存在的小节` | `guides/maintenance.md#恢复流程` |

保存后重新运行带 `--only-failed` 的 JSON 命令。此时 `build/link-audit/report.json` 的内容应为 `[]`，退出码为 `0`。
