# 图书服务离线接口手册示例

本目录提供同一份原创“纸舟图书服务”规范的 OpenAPI 3.1 YAML 和 JSON 版本。规范包括按标签分组的书目查询、图书详情和借阅接口，覆盖路径与查询参数、必填请求体、状态码、请求和响应示例，以及同文件内的 schema 引用。

## 生成并打开

在仓库根目录安装 Doc Forge 后，分别生成 YAML 与 JSON 手册：

```sh
python -m pip install -e .
doc-forge openapi-docs examples/openapi_handbook/openapi.yaml --out dist/book-handbook-yaml
doc-forge openapi-docs examples/openapi_handbook/openapi.json --out dist/book-handbook-json
```

打开任一输出目录中的 `index.html` 即可离线浏览，无需启动 Web 服务。生成器不会请求 `servers` 中的服务地址，也不会执行示例请求。接口页面中的 curl 命令仅供复制和参考。

运行真实 CLI 与浏览器冒烟检查：

```sh
python examples/openapi_handbook/smoke.py
```

该脚本分别构建两个规范，并通过 Playwright 在浏览器离线模式下打开生成的页面，检查搜索、响应结构跳转、curl 复制和页面资源。

## 引用与结构边界

规范只使用当前文件内的 JSON Pointer `$ref`。外部 URL 或其他文件的 `$ref` 不会被下载或跟随，应在输入文件中补齐定义后再生成。

手册重点呈现常见的路径、查询、请求头和请求体参数，以及 JSON schema 与示例。以下内容不会完整呈现，需人工核对原规范：OpenAPI URL 或其他文件中的引用，`$dynamicRef`、`$recursiveRef`、回调和 Webhook，`allOf`、`oneOf`、`anyOf`、`not` 及条件组合 schema 的校验语义，枚举、范围和正则等 schema 约束，参数 `style` 和 `explode` 序列化规则，响应头与响应链接，以及 multipart 和二进制请求体。生成结果仅是接口说明，不代表真实服务实现。

示例规范以 CC0 1.0 方式发布，详见 [LICENSE](LICENSE)。
