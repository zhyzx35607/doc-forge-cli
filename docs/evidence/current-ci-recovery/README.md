# CI 故障诊断与发行包离线复验

历史工作流解析错误已由 main 修复。此次将现有的发行包统一复验接入 CI，并保存安装与浏览器证据；未修改产品源码、既有测试、断言或冒烟脚本。

## 失败定位与访问限制

- 失败运行：[50466838245](https://github.com/zhyzx35607/doc-forge-cli/actions/runs/50466838245)。
- 失败提交：`f9cf5a4cc2490ae35b615a44a432d52f09cb2ddf`，属于旧的可打印手册分支。
- 首个有效错误：`Invalid workflow file: .github/workflows/ci.yml#L1`；第 21 行报 `Unrecognized named-value: 'runner'`，表达式为 `runner.temp`。
- 第 21–25 行在 `jobs.test.env` 中使用了该位置不可用的上下文。工作流未启动作业，该次运行没有测试检查记录。
- main `c211b87eeae86c1705c33b782f10a12a62ac6bbf` 已改为在步骤中读取 `$RUNNER_TEMP`，再写入 `$GITHUB_ENV`；对应运行 [50472744735](https://github.com/zhyzx35607/doc-forge-cli/actions/runs/50472744735) 已成功。这只能证明该历史提交。

已实际执行以下命令，均因 `gh` 未认证退出 `4`：

```sh
gh run list --workflow ci.yml --limit 10 --json databaseId,headSha,status,conclusion,url
gh run view 50466838245 --log-failed
```

[访问输出](gh-history-access.log)保留了实际错误。匿名下载 runner 日志返回 `403`，因此没有取得原始作业日志；[公开错误注解](historical-annotation.txt)是运行页面上的原文摘录，不能替代完整原始日志。[相关运行](historical-runs.json)和[失败版本工作流](historical-workflow.txt)用于交叉核对。

最小复现只需解析失败版本的工作流，不需要运行项目：

```sh
"$TMPDIR/tools/actionlint" docs/evidence/current-ci-recovery/historical-workflow.txt
"$TMPDIR/tools/actionlint" .github/workflows/ci.yml
```

实际核验使用同一失败工作流的临时副本；[历史复现输出](historical-minimal-reproduction.log)退出 `1`，[当前工作流检查](workflow-validation.log)退出 `0`。

| 类别 | 诊断与处理 |
| --- | --- |
| 工作流与环境 | 历史根因是上下文不可用，main 已修复；保留现有修复。 |
| 产品代码 | 历史作业没有运行，不支持额外修改 `src/`。当前既有测试通过。 |
| 依赖 | 历史错误发生在依赖安装前。本地离线回放曾缺少锁定依赖缓存，补齐与锁文件哈希匹配的包后重试通过，未修改版本或锁文件。 |
| 打包 | 新建环境安装实际 wheel 后验证通过；此次让 CI 持续覆盖这一安装边界。 |

## 实际补丁

[实现补丁](implementation.patch)只涉及工作流和根 README：

1. 搜索步骤改用已有 `scripts/smoke_docforge_current_ci_recovery.py`。该入口构建 wheel，在全新临时环境安装，从源码目录外调用正式 CLI，并继续执行原有 `smoke_offline_search.py`。
2. 搜索证据上传路径随统一入口的嵌套目录调整；增加安装日志、报告及 wheel 的 CI 产物。缺失产物仍按错误处理。
3. 中文 README 补充统一复验与 CI 证据下载说明。

原验证范围保留；没有删除、跳过或弱化测试、断言和成功条件。`push` 与 `pull_request` 仍只针对 `main`。证据目录不包含 wheel、虚拟环境、缓存、ZIP 或构建产物。

## 本地完整验证

验证时 HEAD 为 `82b6706869a69279953a917bb0a665c21d797a89`，带有上述工作流补丁。工作流内容哈希及每个命令的退出码见[结果报告](local-ci-results.json)，所有命令的完整输出见[合并日志](local-ci-full.log)。

- `uv run pytest`：`397 passed in 241.69s`。
- 工作流中 40 个实际执行的 shell 命令块全部通过，8 项产物非空检查全部通过。
- 另有 2 个环境准备命令复用本机已有系统依赖与 Chromium，**未在本地执行**：系统 `apt-get` 安装、`uv run playwright install --with-deps chromium`。未下载浏览器。
- checkout、Python/uv 配置和上传产物等 GitHub Actions 动作不属于本地执行结果；最终提交必须由远端 CI 单独验证。
- 第 22 步冷启动的前三次离线缓存失败完整保留为 `22.log`、`22-retry-01.log`、`22-retry-02.log`，成功输出为 `22-retry-03.log`；后续命令正常继续，未更改工作流命令。

最后一次完整回放的实际命令：

```sh
UV_OFFLINE=1 UV_CACHE_DIR="$TMPDIR/uv-cache" \
UV_FIND_LINKS="$TMPDIR/wheelhouse" \
PIP_FIND_LINKS="$TMPDIR/wheelhouse" PIP_NO_INDEX=1 \
PYTHONUNBUFFERED=1 python3 "$TMPDIR/mission-evidence/resume_local_ci.py"
```

观察到的结束输出：

```text
PASS 40/40 exact workflow run blocks; 8 artifact gates; 2 environment provision commands reused
```

## 安装后真实使用与断网浏览

也已直接运行统一入口：

```sh
UV_CACHE_DIR="$TMPDIR/uv-cache" UV_FIND_LINKS="$TMPDIR/wheelhouse" \
UV_OFFLINE=1 PIP_CACHE_DIR="$TMPDIR/pip-cache" \
python3 scripts/smoke_docforge_current_ci_recovery.py
```

CI 原样执行的命令为 `uv run python scripts/smoke_docforge_current_ci_recovery.py`。[安装报告](installed-cli-verification.json)、[完整安装日志](installed-cli-verification.log)与[浏览器报告](offline-browser-report.json)来自本地完整 CI 中同一次统一复验，结果均为 `passed: true`。

- 实际构建 wheel，SHA256 为 `3ec89ce5e597876fbb60633b2421755920327ecddfab008f02c423d78b694975`；安装到全新虚拟环境，导入路径位于该环境中。
- 使用该环境的 `doc-forge`，在源码目录外生成含中文正文、站内链接、本地 SVG 和附件的站点并打包；随后隔离原始文档和原构建目录。
- 真实 Chromium 在断网条件下分别打开复制目录与 ZIP 解压交付；搜索正文 `青色山脊云图`，结果跳转至 `指南/设备维护.html#校对流程`。英文搜索、高亮、正文链接、本地图片及附件下载也通过。
- 共 14 张截图、56 次请求，请求全部使用 `file:`。外网请求、控制台错误、页面异常、非预期请求失败均为 `0`。
- 原始请求失败记录中有两次下载附件引起的预期 `net::ERR_ABORTED`；附件保存和内容校验成功，报告单独记录为下载导航中止。

![目录交付中的中文正文搜索](目录交付-中文搜索.png)

![ZIP 解压交付中的搜索结果跳转](ZIP交付-中文跳转.png)

## 证据处理与最终提交检查

文本副本仅替换宿主路径、回环地址等环境信息：`$WORKSPACE` 表示仓库，`$TMPDIR` 表示临时根目录，`$PLAYWRIGHT_BROWSERS_PATH` 表示已有浏览器缓存。原始输出保留于临时目录，未改变命令结果或错误。[来源清单](evidence-manifest.json)分别记录原文件与公开副本的 SHA256；日志中的原始哈希对应原文件，不能用来校验脱敏副本。

本目录记录提交前的本地验证。最终提交的 SHA、运行编号、全部工作流及提交检查结果另存于临时证据目录并在交付说明中链接，以避免把提交自身 SHA 写入提交。历史成功、缺失状态、跳过与未完成状态均不作为最终提交通过的证明。
