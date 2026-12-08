"""Generate editable handbook pages from an OpenAPI 3.0 or 3.1 document."""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.parse import urlencode, urlsplit, urlunsplit

import yaml

from doc_forge.api_reference import _slug, generate_reference
from doc_forge.render import build_site

_METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}


def _load_document(path: Path) -> dict[str, Any]:
    try:
        source = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"OpenAPI document is not UTF-8: {path}") from error
    try:
        if path.suffix.lower() == ".json":
            document = json.loads(source)
        else:
            try:
                document = json.loads(source)
            except json.JSONDecodeError:
                document = yaml.safe_load(source)
    except (json.JSONDecodeError, yaml.YAMLError) as error:
        raise ValueError(f"Could not parse OpenAPI document {path}: {error}") from error
    if not isinstance(document, dict):
        raise ValueError(f"OpenAPI document must contain an object: {path}")
    return document


def _external_reference(reference: str) -> bool:
    return reference.startswith("//") or bool(re.match(r"^[a-z][a-z0-9+.-]*:", reference, re.I))


def _collect_external_refs(document: Any, same_file_only: bool = False) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []

    def visit(value: Any, pointer: str = "") -> None:
        if isinstance(value, dict):
            reference = value.get("$ref")
            if isinstance(reference, str) and (
                _external_reference(reference) or (same_file_only and not reference.startswith("#"))
            ):
                found.append((pointer or "/", reference))
            for key, child in value.items():
                escaped = str(key).replace("~", "~0").replace("/", "~1")
                visit(child, f"{pointer}/{escaped}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, f"{pointer}/{index}")

    visit(document)
    return found


def _without_external_refs(value: Any, same_file_only: bool = False) -> Any:
    """Leave an explicit marker where an unsupported document was referenced."""
    if isinstance(value, list):
        return [_without_external_refs(child, same_file_only) for child in value]
    if not isinstance(value, dict):
        return value
    reference = value.get("$ref")
    if isinstance(reference, str) and (
        _external_reference(reference) or (same_file_only and not reference.startswith("#"))
    ):
        return {
            "x-doc-forge-unsupported-ref": reference,
            **{
                key: _without_external_refs(child, same_file_only)
                for key, child in value.items()
                if key != "$ref"
            },
        }
    return {key: _without_external_refs(child, same_file_only) for key, child in value.items()}


def _security_text(requirements: Any, schemes: Any) -> str:
    if requirements is None:
        return "此接口未声明认证要求。"
    if requirements == []:
        return "此接口明确声明无需认证。"
    if not isinstance(requirements, list):
        return "无法呈现已声明的认证要求。"
    lines = ["可使用以下任一组认证要求：", ""]
    if not requirements:
        return "此接口明确声明无需认证。"
    for index, requirement in enumerate(requirements, 1):
        if not isinstance(requirement, dict):
            continue
        lines.append(f"{index}. " + ("; ".join(
            _security_scheme_text(name, scopes, schemes)
            for name, scopes in requirement.items()
        ) or "未指定认证方案。"))
    return "\n".join(lines)


def _security_scheme_text(name: str, scopes: Any, schemes: Any) -> str:
    scheme = schemes.get(name, {}) if isinstance(schemes, dict) else {}
    if not isinstance(scheme, dict):
        scheme = {}
    kind = scheme.get("type", "security scheme")
    details = {
        "apiKey": "API 密钥",
        "http": "HTTP 认证",
        "oauth2": "OAuth 2.0",
        "openIdConnect": "OpenID Connect",
        "mutualTLS": "双向 TLS",
    }.get(kind, str(kind))
    if kind == "apiKey":
        location = {"header": "请求头", "query": "查询参数", "cookie": "Cookie"}.get(
            scheme.get("in"), str(scheme.get("in", "未知位置"))
        )
        details += f"，位于{location} `{scheme.get('name', name)}`"
    elif kind == "http":
        details += f"（{scheme.get('scheme', 'HTTP')}）"
    if isinstance(scopes, list) and scopes:
        details += "；权限范围：" + ", ".join(f"`{scope}`" for scope in scopes)
    return f"`{name}` ({details})"


def _auth_curl_args(requirements: Any, schemes: Any) -> list[str]:
    if not isinstance(requirements, list) or not requirements or not isinstance(requirements[0], dict):
        return []
    args: list[str] = []
    for name in requirements[0]:
        scheme = schemes.get(name, {}) if isinstance(schemes, dict) else {}
        if not isinstance(scheme, dict):
            continue
        kind = scheme.get("type")
        if kind == "apiKey":
            key = str(scheme.get("name") or name)
            location = scheme.get("in")
            if location == "header":
                args.extend(["-H", f"{key}: YOUR_API_KEY"])
            elif location == "cookie":
                args.extend(["-H", f"Cookie: {key}=YOUR_API_KEY"])
            elif location == "query":
                args.append("--doc-forge-query-key:" + urlencode({key: "YOUR_API_KEY"}))
        elif kind == "http" and str(scheme.get("scheme", "")).lower() == "bearer":
            args.extend(["-H", "Authorization: Bearer YOUR_TOKEN"])
        elif kind == "http" and str(scheme.get("scheme", "")).lower() == "basic":
            args.extend(["-u", "YOUR_USERNAME:YOUR_PASSWORD"])
        elif kind == "http" and str(scheme.get("scheme", "")).lower() == "digest":
            args.extend(["--digest", "-u", "YOUR_USERNAME:YOUR_PASSWORD"])
        elif kind in {"oauth2", "openIdConnect"}:
            args.extend(["-H", "Authorization: Bearer YOUR_ACCESS_TOKEN"])
        elif kind == "mutualTLS":
            args.extend(["--cert", "YOUR_CLIENT_CERT", "--key", "YOUR_CLIENT_KEY"])
    return args


def _with_auth(command: str, requirements: Any, schemes: Any) -> str:
    args = _auth_curl_args(requirements, schemes)
    if not args:
        return command
    import shlex

    query_keys = [arg.partition(":")[2] for arg in args if arg.startswith("--doc-forge-query-key:")]
    args = [arg for arg in args if not arg.startswith("--doc-forge-query-key:")]
    parts = shlex.split(command)
    url = parts[-1]
    if query_keys:
        parsed = urlsplit(url)
        query = parsed.query + ("&" if parsed.query else "") + "&".join(query_keys)
        parts[-1] = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, query, ""))
    # The generated command is shell-quoted already; parse and rebuild to add auth safely.
    return " ".join(shlex.quote(part) for part in [*parts[:-1], *args, parts[-1]])


def _nullable_fields(schema: Any, prefix: str = "") -> list[str]:
    if not isinstance(schema, dict):
        return []
    fields: list[str] = []
    properties = schema.get("properties")
    if isinstance(properties, dict):
        for name, child in properties.items():
            path = f"{prefix}.{name}" if prefix else str(name)
            if isinstance(child, dict):
                child_type = child.get("type")
                is_nullable = child.get("nullable") is True or (
                    isinstance(child_type, list) and "null" in child_type
                )
                if is_nullable:
                    fields.append(path)
                fields.extend(_nullable_fields(child, path))
    return fields


def _annotate_pages(
    pages: dict[str, str],
    document: dict[str, Any],
    external: list[tuple[str, str]],
    same_file_only: bool = False,
) -> None:
    version = str(document.get("openapi", ""))
    info = document.get("info", {})
    components = document.get("components", {})
    schemes = components.get("securitySchemes", {}) if isinstance(components, dict) else {}
    paths = document.get("paths", {})
    operations: dict[tuple[str, str], dict[str, Any]] = {}
    if isinstance(paths, dict):
        for route, path_item in paths.items():
            if not isinstance(path_item, dict):
                continue
            for method, operation in path_item.items():
                if str(method).lower() in _METHODS and isinstance(operation, dict):
                    operations[(str(method).lower(), str(route))] = operation

    # Add declared authentication and clearly label generated curl placeholders.
    for page_path, source in list(pages.items()):
        if not page_path.startswith("tags/") or "/index.md" in page_path:
            continue
        route_match = re.search(r"^`([A-Z]+) (.+)`$", source, re.MULTILINE)
        curl_match = re.search(r"```sh\n(.*?)\n```", source, re.DOTALL)
        if not route_match:
            continue
        operation = operations.get((route_match.group(1).lower(), route_match.group(2)))
        if operation is None:
            continue
        requirements = operation.get("security", document.get("security"))
        security = _security_text(requirements, schemes)
        if curl_match:
            command = _with_auth(curl_match.group(1), requirements, schemes)
            note = (
                "`YOUR_` 开头的值是自动生成的占位符，不是规范提供的示例。运行命令前请替换凭据占位值。"
            )
            source = source[:curl_match.start()] + f"{note}\n\n```sh\n{command}\n```" + source[curl_match.end():]
        security_section = f"\n\n## Security\n\n{security}\n"
        marker = "\n## Parameters"
        if marker in source:
            source = source.replace(marker, security_section + marker, 1)
        pages[page_path] = source

    # Surface OpenAPI 3.0 nullable and 3.1 null-union properties on schema pages.
    schemas = components.get("schemas", {}) if isinstance(components, dict) else {}
    if isinstance(schemas, dict):
        for name, schema in schemas.items():
            nullable = _nullable_fields(schema)
            page = f"schemas/{_slug(str(name))}.md"
            if nullable and page in pages:
                lines = "\n".join(f"- `{field}`" for field in nullable)
                pages[page] = pages[page].replace(
                    "\n## Example",
                    f"\n## Nullable properties\n\n{lines}\n\n## Example",
                    1,
                ) if "\n## Example" in pages[page] else pages[page].rstrip() + f"\n\n## Nullable properties\n\n{lines}\n"

    title = info.get("title", "API") if isinstance(info, dict) else "API"
    report = [f"# OpenAPI 生成报告：{title}", "", f"OpenAPI 版本：`{version or 'unknown'}`。", ""]
    if external:
        report.extend([
            "以下外部引用不会被读取或展开，其内容已从生成页面中省略。",
            "",
            "| OpenAPI 位置 | 外部引用 |",
            "| --- | --- |",
        ])
        for location, reference in external:
            escaped_reference = reference.replace("|", "\\|")
            report.append(f"| `{location}` | `{escaped_reference}` |")
    else:
        report.append("未发现不支持的外部引用。")
    limitations = [
        "",
        "## 未完整呈现的结构",
        "",
        "- OpenAPI 文档 URL 中的 `$ref` 不会被获取或展开。",
        "- `$dynamicRef`、`$recursiveRef`、回调和 Webhook 不会生成接口页面。",
        "- `allOf`、`oneOf`、`anyOf`、`not` 及条件组合 schema 不会展开其校验语义。",
        "- schema 的枚举、范围、正则等校验约束未完整列出。",
        "- 参数 `style`、`explode` 等序列化规则不会应用到 curl 示例。",
        "- 响应头、响应链接以及 multipart、二进制请求体不会完整呈现。",
        "",
        "生成器只读取本地规范，不会向规范中的服务器发送请求。",
    ]
    if same_file_only:
        limitations.insert(5, "- 其他文件中的 `$ref` 不会读取或展开。")
    report.extend(limitations)
    pages["reports/openapi-report.md"] = "\n".join(report).rstrip() + "\n"
    index = pages.get("index.md", "").rstrip()
    pages["index.md"] = index + "\n\n## 生成报告\n\n[不支持的引用和生成说明](reports/openapi-report.md)\n"


def generate_handbook(
    spec_path: Path,
    base_url: str | None = None,
    *,
    same_file_only: bool = False,
) -> dict[str, str]:
    """Return generated Markdown pages keyed by relative POSIX path.

    Only local references are expanded. External references are listed in a report,
    and remain unexpanded in generated content. The function writes no output files.
    """
    source = Path(spec_path).resolve()
    if not source.is_file():
        raise ValueError(f"OpenAPI document does not exist: {source}")
    document = _load_document(source)
    version = document.get("openapi")
    if not isinstance(version, str) or not re.fullmatch(r"3\.(?:0|1)\.\d+", version):
        raise ValueError("OpenAPI document must declare OpenAPI 3.0.x or 3.1.x")
    external = _collect_external_refs(document, same_file_only)
    sanitized = _without_external_refs(document, same_file_only)

    # Keep the temporary document beside its source so relative local refs still resolve.
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", suffix=source.suffix or ".yaml", dir=source.parent, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
        if source.suffix.lower() == ".json":
            json.dump(sanitized, temporary, ensure_ascii=False)
        else:
            yaml.safe_dump(sanitized, temporary, allow_unicode=True, sort_keys=False)
    try:
        pages = generate_reference(temporary_path, base_url)
    finally:
        temporary_path.unlink(missing_ok=True)
    _annotate_pages(pages, document, external, same_file_only)
    _localize_pages(pages)
    return pages


def _localize_pages(pages: dict[str, str]) -> None:
    """Translate generated labels while preserving text supplied by the specification."""
    for page_path, content in list(pages.items()):
        if page_path == "reports/openapi-report.md":
            content = re.sub(
                r"^(# OpenAPI 生成报告：.+?) API$",
                r"\1",
                content,
                flags=re.MULTILINE,
            )
        content = re.sub(r"^# (.+?) API reference$", r"# \1 接口手册", content, flags=re.MULTILINE)
        content = re.sub(r"^# (.+?) API$", r"# \1 接口", content, flags=re.MULTILINE)
        replacements = {
            "## Endpoint groups": "## 接口分组",
            "## Schemas": "## 数据结构",
            "## Endpoints": "## 接口",
            "## Parameters": "## 参数",
            "### Schemas": "### 数据结构",
            "## Request body": "## 请求体",
            "## Responses": "## 响应",
            "## cURL": "## cURL 示例",
            "## Related schemas": "## 关联数据结构",
            "## Example": "## 示例",
            "## Nullable properties": "## 可空字段",
            "## Security": "## 认证方式",
            "## Generation report": "## 生成报告",
            "**Example**": "**示例**",
            "| Name | In | Type | Required | Description |": "| 名称 | 位置 | 类型 | 必填 | 说明 |",
            "| Property | Type | Required | Description |": "| 字段 | 类型 | 必填 | 说明 |",
            "This operation has no parameters.": "此接口没有参数。",
            "Request payload.": "请求数据。",
            "No responses are documented.": "未提供响应说明。",
            "No operations were found in the document.": "文档中没有找到接口。",
            "No authentication schemes.": "未指定认证方案。",
            "Schemas:": "数据结构：",
            "Content type:": "媒体类型：",
            "Schema type:": "结构类型：",
        }
        for original, translated in replacements.items():
            content = content.replace(original, translated)
        for original, translated in {
            "| path |": "| 路径 |",
            "| query |": "| 查询 |",
            "| header |": "| 请求头 |",
            "| cookie |": "| Cookie |",
        }.items():
            content = content.replace(original, translated)
        content = re.sub(
            r"^(\| `[^`]+` \| [^|]+ \| [^|]+ \| )(yes|no)( \|.*)$",
            lambda match: match.group(1) + ("是" if match.group(2) == "yes" else "否") + match.group(3),
            content,
            flags=re.MULTILINE,
        )
        content = re.sub(
            r"^(\| `[^`]+` \| [^|]+ \| )(yes|no)( \|.*)$",
            lambda match: match.group(1) + ("是" if match.group(2) == "yes" else "否") + match.group(3),
            content,
            flags=re.MULTILINE,
        )
        content = content.replace("Base URL:", "基础 URL：")
        content = content.replace("; schema:", "；数据结构：")
        content = re.sub(r"^Type: ", "类型：", content, flags=re.MULTILINE)
        content = re.sub(r"Endpoints tagged \*\*(.+?)\*\* in (.+?)\.", r"\2 中标记为 **\1** 的接口。", content)
        pages[page_path] = content


def build(spec_path: Path, output_dir: Path, base_url: str | None = None) -> Path:
    """Generate a ready-to-open Chinese static site from one local OpenAPI document."""
    source = Path(spec_path).resolve()
    output = Path(output_dir).resolve()
    pages = generate_handbook(source, base_url, same_file_only=True)
    document = _load_document(source)
    info = document.get("info", {})
    title = str(info.get("title", "接口手册")) if isinstance(info, dict) else "接口手册"
    with TemporaryDirectory(prefix=".doc-forge-openapi-", dir=source.parent) as temporary:
        markdown_source = Path(temporary)
        for relative, content in pages.items():
            target = markdown_source / Path(relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        build_site(markdown_source, output, title, locale="zh")
    return output / "index.html"


__all__ = ["build", "generate_handbook"]
