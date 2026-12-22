# 离线图片目录包：第二轮复验

## 历史红灯与已有修复

- 失败运行：[50933826796](https://github.com/zhyzx35607/doc-forge-cli/actions/runs/50933826796)，[test 作业 157232641347](https://github.com/zhyzx35607/doc-forge-cli/actions/runs/50933826796/job/157232641347)。
- 对应完整 `head_sha`：`6264069810c8caf43b6e08fd6074acacb59e82d0`；结论 `failure`。
- [完整原始日志](historical/50933826796-full.log)保留原字节（包括 UTF-8 BOM、ANSI 与时间戳），共 123376 字节；SHA-256 为 `64f17cfa105abe0f057a06d79a57aa19c03e57345e7255dcb31cff3751b905cf`。不是认证失败响应，也不是仅摘录失败行。
- 首个导致作业失败的有效异常位于原日志第 945 行：`2026-12-22T00:21:36.6735087Z mkdir: Already exists`；第 946 行报告退出码 1。此前便携单文件 smoke 已成功，此时离线图片目录包 Python smoke 尚未启动。后续缺少 artifact、清理子模块警告不是首因。

失败 SHA 的 workflow 原命令如下；[机器可执行原文](historical/original-command.sh)及 [workflow 快照](historical/workflow-at-failure.yml)一并保存：

```bash
set -o pipefail
mkdir -p "$GITHUB_WORKSPACE/.artifacts/offline-html-bundle"
uv run python scripts/smoke_offline_html_bundle.py --output-dir "$GITHUB_WORKSPACE/.artifacts/offline-html-bundle" 2>&1 | tee "$GITHUB_WORKSPACE/.artifacts/offline-html-bundle/verification.log"
```

Git 快照佐证：`git ls-tree 6264069810c8caf43b6e08fd6074acacb59e82d0 .artifacts` 的模式为 `120000`，它跟踪了绝对符号链接 `/data/factory-tmp/auto-20261222-docforge-portable-html-images/artifacts`。该路径不属于 GitHub runner，不能用于工作流产物目录。

本轮将此链接原样还原到独立 fixture，以 `bwrap` 将宿主文件系统只读挂载、仅 fixture 可写，并隔离所有命名空间，使用 `bash --noprofile --norc -e -o pipefail` 执行上述原命令。见 [复现参数与退出码](historical/reproduction.json)、[完整输出](historical/reproduction.log)、[退出码文件](historical/reproduction.exit-code)。退出码为 1，本机 GNU mkdir 报 `File exists`，同样在 mkdir 阶段停止；不声称与 GitHub runner 的错误字面完全相同，也不向历史任务目录写入任何文件。

`1374a2d` 已移除被跟踪的 `.artifacts` 链接，将所有相关产物移至 `$RUNNER_TEMP/doc-forge-ci`，并使上传路径与之匹配。本轮延续该修复，不重复改产品源码。

## 1374a2d 的远端检查

完整提交：`1374a2df504fa03d583423ecfeb97958c0125e86`。

| 对象 | 地址 | 实际结论 |
| --- | --- | --- |
| CI 工作流 | [50963344484](https://github.com/zhyzx35607/doc-forge-cli/actions/runs/50963344484) | `completed / success` |
| 唯一 CI 检查 `test` | [157330902546](https://github.com/zhyzx35607/doc-forge-cli/actions/runs/50963344484/job/157330902546) | `completed / success` |
| 对应 PR | [#132](https://github.com/zhyzx35607/doc-forge-cli/pull/132) | head 为上述提交 |

API 记录见 [检查响应](github/checks-1374a2d.json)、[运行响应](github/runs-1374a2d.json)及[保护规则摘录](github/protection-summary.json)。检查完成于 `2026-12-22T03:32:50Z`。查询时 `main.protected=false`，`required_status_checks.enforcement_level=off`，contexts/checks 及 rules 为空；受保护分支必需检查接口返回 401，不能将该接口的认证错误当成规则证据。这里的“CI 必需检查”指 workflow 的唯一 `test` 作业，不虚构平台强制的 required-check 集合。

## 本轮范围

1. 保留 `smoke_docforge_offline_images_recovery.py --launch` 作为独立复验；按 reviewer 要求撤回 `.github/workflows/ci.yml` 对该 smoke 的新增调用与产物上传，不把它描述为 CI 步骤。
2. 补齐本地 workflow 回放器的 `$GITHUB_ENV` 传播、原命令、退出码与产物存在性/哈希记录；不将本地回放声称为 GitHub action 执行。
3. 补交历史原始证据及正式 CLI 的真实浏览器复验。不修改无关告警，未发现需要修改产品源码的缺陷。

## 本地验证与环境边界

正式 CLI 冒烟独立运行已成功，退出码 0：安装后的 `doc-forge html` 导出两篇中文互链 Markdown 和本地 SVG，再实际移动到多层含空格路径、删除源资料和原导出路径，由断网 Chromium 通过 `file://` 验证图片解码及中文双向链接。旧的图片目录包 smoke 在补齐本地代理的 `NO_PROXY` 后也成功。

本机 PyPI 域名被 hosts 指向回环地址，安装时使用工作区外的本地 CONNECT 透传代理；不修改全局 hosts、不关闭 TLS 验证、不变更 `uv.lock`。为避免代理误收本地 HTTP smoke，设置 `NO_PROXY=127.0.0.1,localhost,::1`。首次直连依赖失败，以及漏设 NO_PROXY 导致的 501，保留在工作区外运行记录中，不归因于产品。

本地 workflow 回放与独立浏览器证据必须分别记录；GitHub 的 checkout/setup/upload actions 不在本地执行，本地回放不能替代远端 required-check 结论。`1374a2d` 的远端成功记录仅适用于该提交，不延伸至 `1eab7a5` 或其后续提交。
