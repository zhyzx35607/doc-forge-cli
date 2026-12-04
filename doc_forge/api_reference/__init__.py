"""Generate handbook pages from a local OpenAPI 3 document."""

from __future__ import annotations

import json
import posixpath
import re
import unicodedata
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote, unquote, urlencode, urlsplit, urlunsplit

import yaml


def _slug(value: str) -> str:
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", value)
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return value or "item"


def _md(value: Any) -> str:
    """Escape a short value for use in Markdown table cells and headings."""
    return str(value).replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ").replace("`", "\\`")


def _description(value: Any) -> str:
    return str(value).strip() if value else ""


def _json(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True)


def _example_value(container: dict[str, Any]) -> Any:
    if "example" in container:
        return container["example"]
    examples = container.get("examples")
    if isinstance(examples, dict):
        for example in examples.values():
            if isinstance(example, dict) and "value" in example:
                return example["value"]
    return None


class _OpenAPI:
    """Loads a root OpenAPI document and resolves local file and JSON-pointer refs."""

    def __init__(self, source: Path):
        self.source = source.resolve()
        self.documents: dict[Path, dict[str, Any]] = {}
        self.schemas: dict[tuple[Path, str], dict[str, Any]] = {}
        self.schema_paths: dict[tuple[Path, str], str] = {}
        self.schema_names: dict[tuple[Path, str], str] = {}
        self.root = self._load(self.source)

    def _load(self, path: Path) -> dict[str, Any]:
        path = path.resolve()
        if path not in self.documents:
            if not path.is_file():
                raise ValueError(f"OpenAPI reference file does not exist: {path}")
            try:
                content = path.read_text(encoding="utf-8")
            except UnicodeDecodeError as error:
                raise ValueError(f"OpenAPI document is not UTF-8: {path}") from error
            try:
                if path.suffix.lower() == ".json":
                    document = json.loads(content)
                else:
                    try:
                        document = json.loads(content)
                    except json.JSONDecodeError:
                        document = yaml.safe_load(content)
            except (json.JSONDecodeError, yaml.YAMLError) as error:
                raise ValueError(f"Could not parse OpenAPI document {path}: {error}") from error
            if not isinstance(document, dict):
                raise ValueError(f"OpenAPI document must contain an object: {path}")
            self.documents[path] = document
        return self.documents[path]

    def resolve(self, reference: str, from_path: Path) -> tuple[Any, Path, str]:
        if not isinstance(reference, str) or not reference:
            raise ValueError("OpenAPI $ref must be a non-empty local reference")
        if "://" in reference or reference.startswith("//"):
            raise ValueError(f"Only local OpenAPI references are supported: {reference}")
        file_part, _, fragment = reference.partition("#")
        target_path = (from_path.parent / file_part).resolve() if file_part else from_path.resolve()
        document = self._load(target_path)
        pointer = unquote(fragment)
        if pointer.startswith("/"):
            parts = [part.replace("~1", "/").replace("~0", "~") for part in pointer[1:].split("/")]
        elif pointer:
            raise ValueError(f"Only JSON-pointer OpenAPI references are supported: {reference}")
        else:
            parts = []
        target: Any = document
        try:
            for part in parts:
                target = target[int(part)] if isinstance(target, list) else target[part]
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise ValueError(f"OpenAPI reference does not exist: {reference}") from error
        return target, target_path, pointer

    def is_schema_reference(self, pointer: str) -> bool:
        parts = pointer.lstrip("/").split("/")
        return "schemas" in parts

    def schema(self, reference: str, from_path: Path) -> tuple[tuple[Path, str], dict[str, Any]] | None:
        target, path, pointer = self.resolve(reference, from_path)
        if not self.is_schema_reference(pointer) or not isinstance(target, dict):
            return None
        key = (path, pointer)
        self.schemas[key] = target
        name = pointer.rsplit("/", 1)[-1].replace("~1", "/").replace("~0", "~")
        self.schema_names[key] = name or path.stem
        if key not in self.schema_paths:
            base = _slug(name or path.stem)
            used = set(self.schema_paths.values())
            slug = base
            index = 2
            while slug in used:
                slug = f"{base}-{index}"
                index += 1
            self.schema_paths[key] = f"schemas/{slug}.md"
        return key, target

    def resolve_value(self, value: Any, from_path: Path, stack: frozenset[tuple[Path, str]] = frozenset()) -> Any:
        if isinstance(value, list):
            return [self.resolve_value(item, from_path, stack) for item in value]
        if not isinstance(value, dict):
            return value
        reference = value.get("$ref")
        if reference:
            resolved, target_path, pointer = self.resolve(reference, from_path)
            key = (target_path, pointer)
            if key in stack:
                merged = {key: item for key, item in value.items() if key != "$ref"}
            else:
                expanded = self.resolve_value(resolved, target_path, stack | {key})
                merged = dict(expanded) if isinstance(expanded, dict) else {"value": expanded}
                siblings = {name: self.resolve_value(item, from_path, stack) for name, item in value.items() if name != "$ref"}
                merged.update(siblings)
            return merged
        return {key: self.resolve_value(item, from_path, stack) for key, item in value.items()}

    def linked_schemas(self, value: Any, from_path: Path) -> list[tuple[tuple[Path, str], dict[str, Any]]]:
        found: dict[tuple[Path, str], dict[str, Any]] = {}
        visited: set[tuple[Path, str]] = set()

        def walk(item: Any, current_path: Path) -> None:
            if isinstance(item, list):
                for child in item:
                    walk(child, current_path)
            elif isinstance(item, dict):
                reference = item.get("$ref")
                if reference:
                    result = self.schema(reference, current_path)
                    if result:
                        key, schema = result
                        found[key] = schema
                    resolved, next_path, pointer = self.resolve(reference, current_path)
                    key = (next_path, pointer)
                    if key not in visited:
                        visited.add(key)
                        walk(resolved, next_path)
                for child in item.values():
                    walk(child, current_path)

        walk(value, from_path)
        return list(found.items())


def _type(schema: Any) -> str:
    if not isinstance(schema, dict):
        return "—"
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    value = schema.get("type", "object" if "properties" in schema else "—")
    if isinstance(value, list):
        value = " | ".join(value)
    if value == "array" and isinstance(schema.get("items"), dict):
        return f"array of {_type(schema['items'])}"
    if schema.get("format"):
        return f"{value} ({schema['format']})"
    return str(value)


def _linked_schema_list(
    api: _OpenAPI, value: Any, from_path: Path, page_path: str,
) -> str:
    links = api.linked_schemas(value, from_path)
    if not links:
        return ""
    prefix = PurePosixPath(page_path).parent
    rows = []
    for key, schema in links:
        target = PurePosixPath(api.schema_paths[key])
        href = quote(posixpath.relpath(target.as_posix(), prefix.as_posix()), safe="/-._~")
        label = api.schema_names[key]
        description = _description(schema.get("description"))
        tail = f" — {description}" if description else ""
        rows.append(f"- [{_md(label)}]({href}){tail}")
    return "\n".join(rows)


def _example_blocks(container: dict[str, Any], language: str = "json") -> str:
    values: list[tuple[str, Any]] = []
    if "example" in container:
        values.append(("Example", _redact_example(container["example"])))
    examples = container.get("examples")
    if isinstance(examples, dict):
        for name, example in examples.items():
            if isinstance(example, dict):
                if "value" in example:
                    values.append((str(example.get("summary") or name), _redact_example(example["value"])))
                elif example.get("externalValue"):
                    values.append((str(example.get("summary") or name), f"Example available at {example['externalValue']}"))
    blocks = []
    seen: set[str] = set()
    for title, value in values:
        rendered = _json(value) if language == "json" else str(value)
        if rendered in seen:
            continue
        seen.add(rendered)
        blocks.append(f"**{_md(title)}**\n\n```{language}\n{rendered}\n```")
    return "\n\n".join(blocks)


def _render_parameter(parameter: dict[str, Any]) -> str:
    location = parameter.get("in", "unknown")
    required = "yes" if parameter.get("required") else "no"
    schema = parameter.get("schema", {})
    description = _description(parameter.get("description")) or _description(schema.get("description") if isinstance(schema, dict) else "")
    return f"| `{_md(parameter.get('name', 'parameter'))}` | {_md(location)} | {_md(_type(schema))} | {required} | {_md(description)} |"


def _redact_example(value: Any) -> Any:
    secret = re.compile(r"(?:password|passwd|token|secret|credential|authorization|api[_-]?key|bearer|private[_-]?key)", re.IGNORECASE)
    if isinstance(value, dict):
        return {key: "<redacted>" if secret.search(str(key)) else _redact_example(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact_example(item) for item in value]
    return value


def _curl_url(base_url: str, path: str, parameters: list[dict[str, Any]]) -> str:
    path_values: dict[str, str] = {}
    query_values: list[tuple[str, str]] = []
    for parameter in parameters:
        name = str(parameter.get("name", ""))
        schema = parameter.get("schema", {})
        value = parameter.get("example", _example_value(parameter))
        credential_parameter = bool(re.search(r"(?:password|passwd|token|secret|credential|authorization|api[_-]?key|bearer|private[_-]?key)", name, re.IGNORECASE))
        if credential_parameter:
            value = None
        if value is None and not credential_parameter and isinstance(schema, dict):
            value = schema.get("example", schema.get("default"))
        value = str(value) if value is not None else f"YOUR_{_slug(name).replace('-', '_').upper()}"
        if parameter.get("in") == "path":
            path_values[name] = quote(value, safe="")
        elif parameter.get("in") == "query":
            query_values.append((name, value))
    rendered_path = re.sub(r"\{([^{}]+)\}", lambda match: path_values.get(match.group(1), f"YOUR_{_slug(match.group(1)).replace('-', '_').upper()}"), path)
    split = urlsplit(base_url)
    prefix = split.path.rstrip("/")
    final_path = f"{prefix}/{rendered_path.lstrip('/')}"
    query = urlencode(query_values, doseq=True)
    return urlunsplit((split.scheme, split.netloc, final_path, query, ""))


def _curl_example(method: str, base_url: str, path: str, parameters: list[dict[str, Any]], request_body: Any) -> str:
    args = ["curl", "--globoff", "-X", method.upper()]
    media = ""
    payload: Any = None
    if isinstance(request_body, dict):
        content = request_body.get("content", {})
        if isinstance(content, dict):
            media = next((item for item in content if item == "application/json" or item.endswith("+json")), "")
            if not media:
                media = next((item for item in content if item.startswith("application/")), "")
            media_spec = content.get(media, {}) if media else {}
            payload = _example_value(media_spec) if isinstance(media_spec, dict) else None
            if payload is None and isinstance(media_spec, dict):
                schema = media_spec.get("schema", {})
                payload = _example_value(schema) if isinstance(schema, dict) else None
    if media and "json" in media:
        args.extend(["-H", f"Content-Type: {media}"])
        if payload is not None:
            safe_payload = _redact_example(payload)
            if isinstance(safe_payload, str):
                safe_payload = "<REDACTED_EXAMPLE>"
            args.extend(["--data", _json(safe_payload)])
    elif media and payload is not None:
        safe_payload = _redact_example(payload)
        body = _json(safe_payload) if isinstance(safe_payload, (dict, list)) else "<REDACTED_EXAMPLE>"
        args.extend(["-H", f"Content-Type: {media}", "--data", body])
    args.append(_curl_url(base_url, path, parameters))
    import shlex

    return " ".join(shlex.quote(arg) for arg in args)


def _validated_base_url(value: str | None, root: dict[str, Any]) -> str:
    if value is None:
        servers = root.get("servers", [])
        value = servers[0].get("url") if servers and isinstance(servers[0], dict) else None
        if not value:
            value = "https://api.example.com"
    if not isinstance(value, str) or any(ord(char) < 32 for char in value):
        raise ValueError("Base URL must be an absolute HTTP or HTTPS URL without credentials")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Base URL must be an absolute HTTP or HTTPS URL without credentials, query, or fragment")
    return value.rstrip("/")


def _schema_page(api: _OpenAPI, key: tuple[Path, str], schema: dict[str, Any]) -> str:
    name = api.schema_names[key]
    rows: list[str] = []
    properties = schema.get("properties", {})
    required = set(schema.get("required", []))
    if isinstance(properties, dict) and properties:
        rows.extend(["| Property | Type | Required | Description |", "| --- | --- | --- | --- |"])
        for property_name, prop in properties.items():
            prop = prop if isinstance(prop, dict) else {}
            rows.append(
                f"| `{_md(property_name)}` | {_md(_type(prop))} | {'yes' if property_name in required else 'no'} | {_md(prop.get('description', ''))} |"
            )
    elif schema.get("type") == "array":
        rows.append(f"Items: {_md(_type(schema.get('items', {})))}")
    else:
        rows.append(f"Type: {_md(_type(schema))}")
    body = [f"# {name}", "", _description(schema.get("description")), "", *rows]
    related = _linked_schema_list(api, schema, key[0], api.schema_paths[key])
    if related:
        body.extend(["", "## Related schemas", "", related])
    example = _example_blocks(schema)
    if example:
        body.extend(["", "## Example", "", example])
    return "\n".join(item for item in body if item is not None).rstrip() + "\n"


def generate_reference(spec_path: Path, base_url: str | None = None) -> dict[str, str]:
    """Convert a local OpenAPI 3.x document into Markdown pages.

    Returned keys are relative POSIX paths beneath a handbook's ``api-reference``
    directory. The function performs no network access and writes no files.
    """
    api = _OpenAPI(Path(spec_path))
    root = api.root
    version = root.get("openapi")
    if not isinstance(version, str) or not re.match(r"^3\.\d+(?:\.|$)", version):
        raise ValueError("OpenAPI document must declare an OpenAPI 3.x version")
    info = root.get("info")
    if not isinstance(info, dict) or not isinstance(info.get("title"), str):
        raise ValueError("OpenAPI document must include info.title")  # noqa: TRY004
    base = _validated_base_url(base_url, root)

    paths = root.get("paths")
    if not isinstance(paths, dict):
        raise ValueError("OpenAPI document must include a paths object")  # noqa: TRY004
    tag_descriptions = {
        tag.get("name"): tag.get("description", "")
        for tag in root.get("tags", [])
        if isinstance(tag, dict) and isinstance(tag.get("name"), str)
    }
    tags: dict[str, dict[str, Any]] = {}
    pages: dict[str, str] = {}
    operations: list[dict[str, Any]] = []
    used_tags: dict[str, str] = {}
    for route, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue
        shared_parameters = path_item.get("parameters", [])
        for method, operation in path_item.items():
            method_lower = str(method).lower()
            if method_lower not in {"get", "put", "post", "delete", "options", "head", "patch", "trace"} or not isinstance(operation, dict):
                continue
            resolved_operation = api.resolve_value(operation, api.source)
            raw_parameters = [*shared_parameters, *operation.get("parameters", [])]
            parameters = [*shared_parameters, *resolved_operation.get("parameters", [])]
            resolved_parameters = [api.resolve_value(parameter, api.source) for parameter in parameters if isinstance(parameter, dict)]
            declared_tags = resolved_operation.get("tags")
            operation_tags = [tag for tag in declared_tags if isinstance(tag, str)] if isinstance(declared_tags, list) else []
            if not operation_tags:
                operation_tags = ["Other"]
            operation_id = str(resolved_operation.get("operationId") or f"{method_lower}-{route}")
            for tag in operation_tags:
                base_tag_slug = _slug(tag)
                slug = base_tag_slug
                index = 2
                while slug in used_tags and used_tags[slug] != tag:
                    slug = f"{base_tag_slug}-{index}"
                    index += 1
                used_tags[slug] = tag
                tag_entry = tags.setdefault(tag, {"slug": slug, "operations": []})
                base_slug = _slug(operation_id)
                endpoint_slug = base_slug
                existing = {item["slug"] for item in tag_entry["operations"]}
                index = 2
                while endpoint_slug in existing:
                    endpoint_slug = f"{base_slug}-{index}"
                    index += 1
                page_path = f"tags/{slug}/{endpoint_slug}.md"
                record = {
                    "method": method_lower,
                    "route": str(route),
                    "operation": resolved_operation,
                    "raw_operation": operation,
                    "raw_parameters": raw_parameters,
                    "parameters": resolved_parameters,
                    "request_body": api.resolve_value(resolved_operation.get("requestBody", {}), api.source),
                    "tag": tag,
                    "operation_id": operation_id,
                    "page": page_path,
                    "slug": endpoint_slug,
                }
                tag_entry["operations"].append(record)
                operations.append(record)

    # Render endpoint pages and register every schema reference before writing schemas.
    for item in operations:
        page_path = item["page"]
        operation = item["operation"]
        method, route = item["method"], item["route"]
        title = operation.get("summary") or item["operation_id"]
        body: list[str] = [f"# {_md(title)}", "", f"`{method.upper()} {route}`", ""]
        description = _description(operation.get("description"))
        if description:
            body.extend([description, ""])
        body.extend(["## Parameters", ""])
        if item["parameters"]:
            body.extend(["| Name | In | Type | Required | Description |", "| --- | --- | --- | --- | --- |"])
            body.extend(_render_parameter(parameter) for parameter in item["parameters"])
        else:
            body.append("This operation has no parameters.")
        links = _linked_schema_list(api, item["raw_parameters"], api.source, page_path)
        if links:
            body.extend(["", "### Schemas", "", links])

        request_body = item["request_body"]
        if request_body:
            body.extend(["", "## Request body", ""])
            body.append(_description(request_body.get("description")) or "Request payload.")
            for media, media_spec in request_body.get("content", {}).items() if isinstance(request_body.get("content"), dict) else []:
                body.extend(["", f"### `{_md(media)}`"])
                if isinstance(media_spec, dict):
                    schema = media_spec.get("schema", {})
                    if schema:
                        body.append(f"\nSchema type: `{_md(_type(schema))}`.")
                    examples = _example_blocks(media_spec, "json" if "json" in media else "text")
                    if examples:
                        body.extend(["", examples])
                    schema_links = _linked_schema_list(api, item["raw_operation"].get("requestBody", {}), api.source, page_path)
                    if schema_links:
                        body.extend(["", "Schemas:", "", schema_links])

        body.extend(["", "## Responses", ""])
        responses = operation.get("responses", {})
        if isinstance(responses, dict) and responses:
            raw_responses = item["raw_operation"].get("responses", {})
            for status, response in responses.items():
                response = api.resolve_value(response, api.source)
                body.extend([f"### `{_md(status)}` — {_md(response.get('description', ''))}", ""])
                content = response.get("content", {})
                if isinstance(content, dict):
                    for media, media_spec in content.items():
                        if not isinstance(media_spec, dict):
                            continue
                        schema = media_spec.get("schema", {})
                        body.append(f"Content type: `{_md(media)}`" + (f"; schema: `{_md(_type(schema))}`." if schema else "."))
                        examples = _example_blocks(media_spec, "json" if "json" in media else "text")
                        if examples:
                            body.extend(["", examples])
                        raw_response = raw_responses.get(status, {}) if isinstance(raw_responses, dict) else {}
                        schema_links = _linked_schema_list(api, raw_response, api.source, page_path)
                        if schema_links:
                            body.extend(["", "Schemas:", "", schema_links])
                    if not content:
                        body.append("No response body is documented.")
        else:
            body.append("No responses are documented.")

        body.extend(["", "## cURL", "", "```sh", _curl_example(method, base, route, item["parameters"], request_body), "```", ""])
        pages[page_path] = "\n".join(body).rstrip() + "\n"

    for tag, entry in tags.items():
        body = [f"# {_md(tag)} API", "", _description(tag_descriptions.get(tag))]
        if not tag_descriptions.get(tag):
            body.append(f"Endpoints tagged **{_md(tag)}** in {info['title']}.")
        body.extend(["", "## Endpoints", ""])
        for operation in sorted(entry["operations"], key=lambda value: (value["route"], value["method"])):
            target = PurePosixPath(operation["page"]).name
            title = operation["operation"].get("summary") or operation["operation_id"]
            body.append(f"- [{operation['method'].upper()} `{_md(operation['route'])}` — {_md(title)}]({quote(target, safe='/-._~')})")
        pages[f"tags/{entry['slug']}/index.md"] = "\n".join(body).rstrip() + "\n"

    # Schema pages may discover more schemas through nested properties.
    cursor = 0
    schema_keys: list[tuple[Path, str]] = []
    while True:
        keys = list(api.schemas)
        if cursor >= len(keys):
            break
        key = keys[cursor]
        cursor += 1
        schema_keys.append(key)
        api.linked_schemas(api.schemas[key], key[0])
    for key in schema_keys:
        pages[api.schema_paths[key]] = _schema_page(api, key, api.schemas[key])

    title = str(info["title"])
    body = [f"# {_md(title)} API reference", "", _description(info.get("description"))]
    body.extend(["", f"OpenAPI {version}. Base URL: `{_md(base)}`.", "", "## Endpoint groups", ""])
    for tag, entry in tags.items():
        href = quote(f"tags/{entry['slug']}/index.md", safe="/-._~")
        description = _description(tag_descriptions.get(tag))
        suffix = f" — {description}" if description else ""
        body.append(f"- [{_md(tag)}]({href}){suffix}")
    if not tags:
        body.append("No operations were found in the document.")
    if api.schemas:
        body.extend(["", "## Schemas", ""])
        for key in schema_keys:
            href = quote(api.schema_paths[key], safe="/-._~")
            schema = api.schemas[key]
            description = _description(schema.get("description"))
            suffix = f" — {description}" if description else ""
            body.append(f"- [{_md(api.schema_names[key])}]({href}){suffix}")
    pages["index.md"] = "\n".join(body).rstrip() + "\n"

    # The manifest is written by the CLI; it only needs to know generated pages.
    return dict(sorted(pages.items()))


__all__ = ["generate_reference"]
