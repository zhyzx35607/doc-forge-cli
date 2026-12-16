# 离线资源包前置双单

任务：auto-20261220-docforge-offline-bundle，Issue #58。
基线：97be85b54aacdea740dc36eed3215b11b9a5c4f4。

## 需求价值单（独立工程评审放行）

- 用户：将一篇或多篇 Markdown 发给同事离线阅读的作者。
- 缺口：现有离线 HTML/站点不提供明确根目录内、按指定 Markdown 及实际图片引用收集的 ZIP，也无导出前清单。
- 交付：真实命令 `doc-forge offline-bundle 文档.md [其他文档.md ...] --root 根目录 --out 离线包.zip`。
- 保留每份 Markdown 与图片的根相对路径和原始字节；只处理明确选择的文档，不递归收集正文链接到的其他文档或附件。
- 导出前显示文档、去重后的本地图片、缺失图片、被拒绝资源、未打包链接。缺失或越界的本地图片阻止生成 ZIP，不增加不完整导出选项。
- 网络图片与外部/非图片链接只报告、不访问；不得声称它们可断网读取。可用 `--dry-run` 仅检查。
- 不新建 HTML 阅读器，不增加依赖，不重写既有解析和链接审计，不引入通用策略层。
- 评审人：独立代理 gates_ci；结论：目标存在明确用户价值，范围不重复现有功能，无需求价值阻断，放行。该结论不是所有者人类批准。

## 实施验收单（独立工程评审放行）

- 最小修改：新增 `doc_forge/offline_bundle/__init__.py`，在既有 `doc_forge/cli.py` 注册命令，独立单测、真实 CLI smoke 与中文 README；CI 增加本功能 smoke。
- 用 MarkdownIt 令牌提取实际 Markdown 图片/链接，支持引用式、嵌套、标题、编码中文路径；忽略代码和未使用定义。HTML 图片若支持，只分析实际 HTML 令牌。
- 显式根目录必填；文档/图片同时校验词法路径和解析符号链接后的真实路径。拒绝绝对图片路径、根外路径、危险归档名称；不扫描整个根目录。
- 检查阶段读取并保存已验证文件的原始 bytes 快照，写 ZIP 时只使用快照，禁止再次按源路径读取。验收检查后替换源文件为根外链接仍不得泄露根外数据。
- 允许真实目标仍在根内的符号链接，归档使用引用的根相对别名，条目为普通文件。验收解压后的原引用可定位，ZIP 不含符号链接条目。
- file: 图片拒绝并阻断；data:、协议相对和其他带协议 URL 仅报告未打包，不访问；无协议绝对本地路径拒绝并阻断。
- 缺图/越界先报告再失败；外链不访问。ZIP 仅含指定 Markdown 和引用的本地图片，不塞入无关文件或报告。相同归档图片仅一份。
- 输出不能覆盖输入、图片或其他根内源文件；写入中间 ZIP 位于 TMPDIR，成功后替换，失败不留下假交付。
- 根内现有文件均禁止作为输出覆盖；根外已有输出仅在成功时原子替换，检查失败保留原 ZIP。输出本身为符号链接时拒绝。
- 验证中文文档与嵌套图片、引用去重、缺失和外部提示、根外及符号链接隔离、源哈希不变；解压后逐项解析实际图片引用。
- 运行完整 pytest、CI 每项产品 smoke 与构建、章节提取/链接审计真实入口、静态编译检查、指定脱敏检查。
- 推送仅任务分支；取得提交完整 SHA 后，独立检查该 SHA 的全部远端必需 CI，缺失/跳过/超时不得称验收通过。
- 评审人：独立代理 bundle_tests；修订后复审结论：原始快照与符号链接别名规则补齐，协议分类、失败保留输出、API 与验收语义明确，无实施阻断，放行。该结论不是所有者人类批准。

## 最小核心 API（供独立复审）

- `BundleFile(path: str, data: bytes)`：根相对 POSIX 归档路径与原始快照。
- `BundleReference(source: str, target: str, reason: str)`：文档路径、原链接、中文原因。
- `BundlePlan(root: Path, documents: tuple[BundleFile, ...], images: tuple[BundleFile, ...], missing: tuple[BundleReference, ...], rejected: tuple[BundleReference, ...], omitted_links: tuple[BundleReference, ...])`；`complete` 属性在 missing/rejected 均为空时为真。
- `inspect_bundle(sources: Iterable[Path], *, root: Path) -> BundlePlan`：只检查并读取根内文件快照，不写输出。
- `write_bundle(plan: BundlePlan, output: Path) -> Path`：拒绝不完整计划，检查输出覆盖边界，写入快照，返回输出路径。
- CLI 为 `offline-bundle`，位置参数 `source` 为一个或多个路径，必填 `--root`、`--out`，可选 `--dry-run`。缺图、越界、输出错误沿用现有 CLI 退出码 2；dry-run 仍不得将缺图判成功。
- 不加入额外清单文件，不改源文件或正文。支持 Markdown 图片/引用式图片与真实 HTML img src；HTML srcset 若未支持则明确报告并阻断，不能伪装成完整交付。

本单是工程独立评审记录，不代表 GitHub 仓库所有者的人类审批；公开 Issue 未定义双单格式或指定审批人。双单分别取得独立工程评审放行后才开始修改仓库功能。
