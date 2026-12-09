# CSV 合并第二轮验收记录

## 命令与结果

```sh
python3 -m pytest -q tests/test_template_merge.py
```

结果：5 项通过。使用示例名单运行以下 CLI 命令，单行预览退出码为 0；批量生成退出码为 0，得到 10 份 Markdown、10 份独立 HTML 和 `index.html`。输出目录由 Python `TemporaryDirectory` 创建并在验证结束后清理。

```sh
python3 -m doc_forge.cli merge examples/template_merge/invitation.md examples/template_merge/attendees.csv --name-field 姓名 --preview 2
python3 -m doc_forge.cli merge examples/template_merge/invitation.md examples/template_merge/attendees.csv --name-field 姓名 --out /data/factory-tmp/auto-20270501-docforge-csv-template-merge/docforge-merge-r2-k5hs0pb8/out
```

完整验收运行 `scripts/smoke-template-merge.py`。系统 Python 没有 Playwright，因此复用了已有的 Playwright/Chromium 环境，执行命令如下：

```sh
python3 - <<'PY'
import runpy
import sys
sys.path.insert(0, '/tmp/venv/image-contact-sheet/lib/python3.12/site-packages')
sys.argv = ['scripts/smoke-template-merge.py']
runpy.run_path('scripts/smoke-template-merge.py', run_name='__main__')
PY
```

结果：冒烟脚本通过中文帮助、单行预览、10 份文档生成、缺字段/重名报告、输入保护和断网浏览。缺少的 `备注` 定位到模板第 17 行，重复姓名定位到 CSV 第 2、3 行；两种校验失败都没有创建输出目录。断网浏览器打开索引并点击 HTML 文档，检查 10 份独立 HTML 的内容、无脚本及无外部请求；字面值 `{{姓名}}` 和 HTML 特殊字符仍按普通文本显示。

检查安装进程时，发现的 `uv sync`/`pip install` 进程工作目录均属于其他工作区，本仓库没有长期停滞的依赖安装。验证复用了已有环境，没有安装依赖。

## 脱敏与敏感信息扫描

```sh
python3 /opt/goal-runner/goal-cards/scripts/desensitize_check.py "$PWD"
gitleaks detect --no-git --source . --redact --no-banner
gitleaks detect --source . --redact --no-banner
```

脱敏检查器扫描 79 个文件，0 个敏感命中、0 个禁用文件。Gitleaks 当前工作树扫描与覆盖 40 个提交的历史扫描均未发现泄漏。
