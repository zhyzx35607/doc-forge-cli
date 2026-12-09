# 设备安装清单示例

`设备安装.md` 是一份可直接导出的原创小型办公室 Wi-Fi 路由器安装与交接清单。它按准备、接线、配置验收和交接分章，包含未完成任务、本地 SVG 连线图和终端命令代码块；示例没有真实网络凭据。

在仓库根目录安装项目后，可生成完整的独立离线手册：

```sh
uv sync
uv run doc-forge checklist-handbook examples/checklist_handbook/设备安装.md \
  --out dist/office-checklist --title "办公室路由器安装"
```

打开 `dist/office-checklist/index.html` 即可浏览和勾选任务。离线手册会复制 `assets/办公室网络连接.svg`，无须联网读取图片、样式或脚本。生成不会修改 `设备安装.md`。

进度存放在本机当前浏览器配置的本地存储中，范围由浏览器配置及打开手册的地址决定，不会写回 Markdown，也不会同步到账号或云端。若要在其他设备继续操作，可在原设备导出 JSON 进度文件，将它与手册目录一同带过去，再在新设备打开同一版本的手册并选择“导入进度”。浏览器可能对直接打开的 `file://` 页面采取不同的存储策略；需要跨刷新稳定保存时，请在手册目录启动本机服务，并持续使用相同地址：

```sh
python3 -m http.server 8000 --bind 127.0.0.1 \
  --directory dist/office-checklist
```

浏览器验收脚本通过已安装的真实 `doc-forge` 命令生成手册，在离线 Chromium 中检查本地图片和代码块、勾选三项、刷新及重开浏览器后的恢复、筛选、导入导出、打印状态和源文件未被改写。运行前需安装项目测试依赖及 Playwright Chromium：

```sh
uv sync --extra test
uv run playwright install chromium
uv run python examples/checklist_handbook/smoke.py
```
