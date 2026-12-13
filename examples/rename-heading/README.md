# Markdown 标题重命名示例

本示例演示重命名中文标题、用行号选中重名标题，并更新源文档和跨文件引用中的链接。代码块里看似标题或链接的文本不会被改动。

## 预览与应用

在仓库根目录运行。预览只显示变更计划，不修改文件；确认后再对临时副本应用：

```sh
demo_root="$(mktemp -d)"
cp -R examples/rename-heading/. "$demo_root"

# 预览第 11 行的第二个“检查清单”。
doc-forge rename-heading "离线交付手册.md" "检查清单" "归档清单" \
  --root "$demo_root" --line 11

# 确认计划后，在副本中应用并检查链接。
doc-forge rename-heading "离线交付手册.md" "检查清单" "归档清单" \
  --root "$demo_root" --line 11 --apply
doc-forge link-audit "$demo_root"
```

应用后，第一处“检查清单”及其链接保持不变，第二处标题变为“归档清单”，指向它的文内和跨文件链接随之更新。`link-audit` 应显示未发现失效链接。代码块中的 `### 检查清单` 和 `#检查清单-1` 示例文本应保持原样。

若省略 `--line`，重复标题会有歧义；可按实际标题所在行传入 `--line 行号`。
