# 离线手册交付复验记录

## 本次 CI 基线

开始本次复验时，提交 `6044067dd93e49cbcc9854f22406cda1e32259e3` 的 PR 工作流已成功运行。[基线工作流运行 50815011254](https://github.com/zhyzx35607/doc-forge-cli/actions/runs/50815011254)

该 `pull_request` 运行、唯一的提交检查、作业和全部 71 个作业步骤均为 `success`。核查时 14 个 Actions 产物均非空且未过期。公开运行、检查、作业和产物元数据可匿名读取。未认证的 `gh run view 50815011254 --log` 退出码为 `4`，原始日志 API 返回 HTTP `403` 并提示需要仓库管理员权限。步骤结论来自公开作业元数据。[运行 50815011254](https://github.com/zhyzx35607/doc-forge-cli/actions/runs/50815011254) · [作业 156822617835](https://github.com/zhyzx35607/doc-forge-cli/actions/runs/50815011254/job/156822617835)

## 历史工作流故障与回放

旧分支 `f9cf5a4cc2490ae35b615a44a432d52f09cb2ddf` 在 `jobs.test.env` 中引用 `runner.temp`。GitHub Actions 解析工作流时报告 `Unrecognized named-value: 'runner'`，作业未启动。main 的 `c211b87eeae86c1705c33b782f10a12a62ac6bbf` 改在步骤中读取 `$RUNNER_TEMP` 并写入 `$GITHUB_ENV`。[历史失败运行 50466838245](https://github.com/zhyzx35607/doc-forge-cli/actions/runs/50466838245) · [历史修复后运行 50472744735](https://github.com/zhyzx35607/doc-forge-cli/actions/runs/50472744735)

在 `82b6706869a69279953a917bb0a665c21d797a89` 和当时的工作流补丁上，本地回放记录了 `397 passed in 241.69s`、40 个成功执行的命令块和 8 项成功的产物非空检查。回放复用本机已有的系统依赖与 Chromium，省略 `apt-get` 安装和 `uv run playwright install --with-deps chromium`。冷启动步骤补齐离线缓存后重试通过。归档也记录了从全新临时环境调用已安装 wheel 的 CLI，以及 14 张断网浏览截图。[历史复验记录](https://github.com/zhyzx35607/doc-forge-cli/blob/13fa505fa9b177387ff24dbdddf8d6c6be4b4dd1/docs/evidence/current-ci-recovery/README.md)

## 本次本地环境与验证进度

本地环境准备时，`apt-get update` 因 `/var/lib/apt/lists/lock` 被占用退出 `100`，联网锁定同步因 PyPI 连接被拒绝失败。首次 pytest 在项目尚未安装时收集失败，报 `ModuleNotFoundError: No module named 'doc_forge'`。将 `setuptools==84.2.1` 加入本地 wheelhouse 后，离线锁定同步成功构建并安装项目。此前的单独冒烟已在断网 Chromium 中通过目录和 ZIP 解压两种交付检查。本次完整本地回放及最终提交的远端运行结果待补录。

## 重新验证的交付问题

- 源 Markdown 的 HTML 图片使用 `srcset="../assets/逗号,图.svg 1x"` 时，`site build` 曾将文件名中的逗号当作分隔符，遗漏本地图片，导致 `site bundle` 失败。构建和打包现在使用同一套候选地址解析。回归测试核对构建站点、目录交付和 ZIP 中的图片字节。[图片回归测试](../../../tests/test_offline_site_bundle.py)
- 同一文档有两个 `Check` 和一个 `A B`。用 `rename-heading` 将第二个 `Check` 改为 `A&B` 后，回归测试确认 Markdown 写入 `## A\&B`，两个链接分别更新为 `#a-b` 和 `#a-b-1`，并在单文件 HTML、文档包 `index.html` 和 `print.html` 中各自跳转到对应标题。[标题回归测试](../../../tests/test_html_export.py)

## 运行与查阅产物

准备 Playwright 和已有 Chromium 后，在仓库根目录运行以下命令。`--output-dir` 指定一个尚不存在的路径。[开发与测试](../../../README.md#开发与测试)

```sh
uv run python scripts/smoke_offline_handbook_ci_recovery.py \
  --output-dir "${TMPDIR:-/tmp}/offline-handbook-ci-recovery"
```

打开对应提交的 CI 运行，从 **Artifacts** 下载“离线手册交付产物完整验证记录”。上传步骤取自 `$RUNNER_TEMP/doc-forge-ci/` 的步骤日志 `offline-handbook-ci-recovery.log` 和 `offline-handbook-ci-recovery/` 目录。[CI 工作流](../../../.github/workflows/ci.yml)

解压下载的产物后，在 `offline-handbook-ci-recovery/` 中查阅以下文件。[离线交付复验脚本](../../../scripts/smoke_offline_handbook_ci_recovery.py)

- `verification.json` 记录文件哈希、CLI 命令与退出码、交付文件清单比对和浏览器检查结果。
- `verification.log` 汇总命令和验证结果，`logs/` 保存各命令的标准输出与错误输出，`screenshots/` 保存两种交付方式的浏览截图。
- `输入留档/中文手册/` 和 `构建留档/阅读站/` 保留验证用 Markdown 与构建站点。
- 双击 `交付 手册/index.html` 或 `解压 手册/index.html` 即可离线浏览。也可将 `离线手册.zip` 解压到另一处，再打开其中的 `index.html`。

CI 还会从全新临时环境验证刚构建的 wheel。“发行包安装验证记录”包含日志、报告和 wheel，“离线包搜索验证记录”包含安装后运行的断网搜索证据。[发行包复验脚本](../../../scripts/smoke_docforge_current_ci_recovery.py)
