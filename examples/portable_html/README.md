# 本地图片便携交付示例

`便携图片示例.md` 只含两级中文标题和两张本地位图：`assets/文档 素材目录.png` 与 `assets/单文件 交付结构.jpg`。文件名包含中文和空格；PNG、JPEG 均为脱敏示意图，不含脚本、远程资源或个人信息，可以直接复制后改写。

在仓库根目录完成安装后运行：

```sh
demo_dir="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-portable-html.XXXXXX")"
doc-forge html examples/portable_html/便携图片示例.md --portable --out "$demo_dir/便携图片示例.html"
printf '用浏览器打开：%s\n' "$demo_dir/便携图片示例.html"
```

双击生成的 `便携图片示例.html` 即可离线阅读。样式和两张本地图片均内嵌在 HTML 中；交付时只需复制这一个文件，不必携带源 Markdown、`assets/` 或其他资源目录。导出只读取源 Markdown 和本地图片，不会改写样例。

验收时可将 HTML 文件单独复制到另一个位置，断网打开复制后的文件，点击目录中的“打开导出页面”，并确认中文正文和两张图片仍然显示。

`--portable` 明确选择单文件交付，默认单文件导出也会内嵌本地图片。HTTP(S) 图片不会下载，页面显示中文占位提示，命令行给出警告；普通本地附件不会自动内嵌或复制。缺失的本地图片会报告中文源文件、行号和图片引用，并停止导出。需要将 HTML 与图片分开放入一个交付目录时，请改用 `--bundle --out 输出目录`，并复制整个输出目录。
