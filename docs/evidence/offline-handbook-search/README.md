# 离线手册全文搜索与章节跳转：验收证据

本目录保留一次真实本地验收的脱敏 JSON、两张原始浏览器截图、可直接打开的完整示例站点和正式 CLI 生成的 ZIP。

## 验收来源

- 时间：2026-12-21 02:37:06 至 02:37:31 UTC，精确时间见 `evidence.json`。
- 环境：干净虚拟环境；使用已有的 `chrome-headless-shell`，无头、离线模式，未下载浏览器。
- 安装：先执行 `python -m pip install -e .` 与 `python -m pip install playwright`；浏览器复用 `/root/.cache/ms-playwright` 中已安装的 Chromium。
- 结果：`passed: true`；构建、打包命令均退出 0；输入资料内容保持不变（`source_unchanged: true`）。
- 整理时仓库基线为 `ac19bf10b7e0d97665c5197d1b0109f18f565371`。验收针对包含本任务未提交改动的工作树；该基线不代表已经包含新脚本，也不是最终提交的独立验收记录。

## 真实命令与路径说明

本轮实际执行的脚本入口如下，宿主路径统一写为占位符：

```sh
cd "<REPOSITORY>"
"<PYTHON>" scripts/smoke_offline_handbook_search.py --output-dir "<EVIDENCE_DIR>"
```

`<REPOSITORY>` 表示仓库根目录，`<PYTHON>` 表示本轮干净虚拟环境中的 Python，`<EVIDENCE_DIR>` 表示完整验收输出目录；它们不是需要原样执行的路径。

脚本实际调用并记录了以下两条正式 CLI，均返回退出码 0；这里将输出目录还原为明确的占位符：

```sh
"<PYTHON>" -m doc_forge site build "<EVIDENCE_DIR>/输入 中文示例" --out "<EVIDENCE_DIR>/原始 构建站点"
"<PYTHON>" -m doc_forge site bundle "<EVIDENCE_DIR>/原始 构建站点" --out "<EVIDENCE_DIR>/离线手册.zip"
```

JSON 中命令参数的 `./输入 中文示例` 等是脱敏后的输出目录相对表示，不应按命令的 `cwd: <REPOSITORY>` 拼接为原始参数。

## 验证结果

搜索词为 **离线检索**。搬移目录与 ZIP 解压副本均得到以下三条结果，顺序一致；标题包含所属文档和章节，结果带有正文命中摘要：

| 顺序 | 结果标题 | 解码后的章节目标 |
| --- | --- | --- |
| 1 | 入门指南 · 本地阅读 | `入门 指南.html#本地阅读` |
| 2 | 运维手册 · 故障排查 | `运维手册.html#故障排查` |
| 3 | 入门指南 · 交付同事 | `入门 指南.html#交付同事` |

- 原站点从 `原始 构建站点` 搬至 `交付 同事/中文 手册`，输入隔离至 `隔离原件/输入 中文示例`；原输入位置与原构建位置均已不存在。
- 分别从搬移目录和 `ZIP 解压手册` 的本地 `index.html` 打开；两份交付均验证三个搜索结果的章节定位，`target` 均为 `true`，并记录标题坐标。
- 正文跨页互链和本地图片 `assets/阅读流程.svg` 均通过；同一文档内从“本地阅读”切换到“交付同事”的章节定位也通过。
- 清空查询后结果数为 0，无匹配查询显示“没有找到匹配内容”，恢复原查询后再次得到 3 条结果。
- 两份交付的 `network_attempts`、`request_failures`、`console_errors`、`page_errors` 均为空。

### 搬移目录：中文正文搜索结果

![搬移目录中显示三条中文正文搜索结果](screenshots/搬移目录-01-中文跨文档及同页章节结果.png)

### ZIP 解压副本：定位“故障排查”

![ZIP 解压副本中故障排查章节高亮定位](screenshots/ZIP解压-04-定位故障排查.png)

两张图片均为本轮 Playwright 截图的原样副本，未重绘或裁切。

## 可打开样例

直接打开 [`sample-site/index.html`](sample-site/index.html) 可在浏览器中本地体验全文搜索；站点使用相对资源路径，解压到中文和空格目录后仍可工作。也可解压 [`sample.zip`](sample.zip)，再打开解压目录中的 `index.html`。

脚本也在完整输出中的搬移目录与 ZIP 解压目录分别验证了搜索、定位、清空、无结果、互链和本地图片。`evidence.json` 记录完整页面结果、命令退出码、目标章节坐标、网络请求及生成文件 SHA-256；本目录只保留两张代表性截图，其它运行日志和截图留在临时验收目录。

## 脱敏与副本核对

提交的 JSON 已将解释器、仓库与输出根替换为占位符或相对路径；已检查本目录文本的宿主路径与敏感信息，两张截图也已目视检查。此说明不表示所有运行输出都天然脱敏：外层终端输出或失败追踪仍可能带有临时宿主路径，分享时需要另行检查。

以下哈希针对本轮 smoke 已生成的脱敏 JSON 与原始截图，不是未脱敏文件的哈希。仓库副本与这些输出逐字节一致：

| 文件 | SHA-256 |
| --- | --- |
| `evidence.json` | `77e5a4e2a93bb6cf30e8f8083d2817ca4b9a1a01bf66c5483a056aed9c038811` |
| `sample.zip` | `5ed9c79a52bc5cfb6d656ed156b48e243bc601e10caab8e2d46b121ba1f8a70f` |
| `screenshots/搬移目录-01-中文跨文档及同页章节结果.png` | `59b1acde9159be181d8046b4366f26616aa4758bbe937fbdcdf73f4b2ba3fa0d` |
| `screenshots/ZIP解压-04-定位故障排查.png` | `f98911ac93c1a9e23d7cdb796bd7b8cce90ff7ee438a2ec2ea488cbf2eec2159` |
