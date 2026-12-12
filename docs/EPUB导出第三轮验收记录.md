# EPUB 导出第三轮验收记录

## 原创示例与真实 CLI 导出

README 指向仓库内可直接运行的原创中文 EPUB 示例：[`examples/epub_export/book/`](../examples/epub_export/book/)。示例包含 `index.md` 和两篇章节文档，使用配置文件设置中文书名、作者、语言与章节顺序，并含本地 SVG 插图、代码块和书内链接。README 的命令不覆盖配置书名：

```sh
uv run doc-forge epub examples/epub_export/book --output dist/山海之间的离线手册.epub
```

命令成功生成 `dist/山海之间的离线手册.epub`。读取 EPUB 容器、OPF、导航和章节后确认：书名为“山海之间的离线手册”，作者为“文档工坊示例组”，语言为 `zh-CN`；阅读顺序为首页、出发前整理资料、在没有网络的地方阅读。目录项目标路径和章节内书内链接均有效，目录导航覆盖标题及章节；EPUB 有 18 个内部链接、4 个代码块和 2 处本地图片引用，SVG 资源已随书打包。

## 测试与冒烟验证

定向测试和真实 CLI 冒烟验证均通过：

```sh
uv run pytest -q tests/test_epub_export.py
uv run python scripts/smoke-epub-export.py
git diff --check
```

定向测试为 3 项通过。冒烟脚本通过真实 `doc-forge epub` 命令生成临时 EPUB，检查中文元数据、目录跳转目标、章节顺序、内部链接片段、代码围栏与本地图片，并在 Chromium 浏览器中渲染章节和加载插图；结果为“3 chapters, contents, links, image, browser render”。`git diff --check` 无输出并以状态码 0 结束。

## 脱敏与敏感信息扫描

```sh
python3 "$(find /opt -path '*/goal-cards/scripts/desensitize_check.py' -print -quit)" "$PWD"
gitleaks detect --no-git --source . --redact --no-banner
gitleaks detect --source . --redact --no-banner
```

脱敏扫描和 Gitleaks 工作树扫描、提交历史扫描结果：待最终扫描完成后补录。
