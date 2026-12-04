"""Generate editable handbook pages from an OpenAPI 3.0 or 3.1 document."""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit, urlunsplit

import yaml

from doc_forge.api_reference import _slug, generate_reference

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


def _collect_external_refs(document: Any) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []

    def visit(value: Any, pointer: str = "") -> None:
        if isinstance(value, dict):
            reference = value.get("$ref")
            if isinstance(reference, str) and _external_reference(reference):
                found.append((pointer or "/", reference))
            for key, child in value.items():
                escaped = str(key).replace("~", "~0").replace("/", "~1")
                visit(child, f"{pointer}/{escaped}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, f"{pointer}/{index}")

    visit(document)
    return found


def _without_external_refs(value: Any) -> Any:
    """Leave an explicit marker where an unsupported document was referenced."""
    if isinstance(value, list):
        return [_without_external_refs(child) for child in value]
    if not isinstance(value, dict):
        return value
    if isinstance(value.get("$ref"), str) and _external_reference(value["$ref"]):
        return {
            "x-doc-forge-unsupported-ref": value["$ref"],
            **{key: _without_external_refs(child) for key, child in value.items() if key != "$ref"},
        }
    return {key: _without_external_refs(child) for key, child in value.items()}


def _security_text(requirements: Any, schemes: Any) -> str:
    if requirements is None:
        return "This operation does not declare a security requirement."
    if requirements == []:
        return "This operation explicitly declares no authentication requirement."
    if not isinstance(requirements, list):
        return "The declared security requirement could not be rendered."
    lines = ["Any one of these declared requirement sets may be used:", ""]
    if not requirements:
        return "This operation explicitly declares no authentication requirement."
    for index, requirement in enumerate(requirements, 1):
        if not isinstance(requirement, dict):
            continue
        lines.append(f"{index}. " + ("; ".join(
            _security_scheme_text(name, scopes, schemes)
            for name, scopes in requirement.items()
        ) or "No authentication schemes."))
    return "\n".join(lines)


def _security_scheme_text(name: str, scopes: Any, schemes: Any) -> str:
    scheme = schemes.get(name, {}) if isinstance(schemes, dict) else {}
    if not isinstance(scheme, dict):
        scheme = {}
    kind = scheme.get("type", "security scheme")
    details = str(kind)
    if kind == "apiKey":
        details += f" in {scheme.get('in', 'unknown location')} `{scheme.get('name', name)}`"
    elif kind == "http":
        details += f" ({scheme.get('scheme', 'HTTP')})"
    elif kind in {"oauth2", "openIdConnect"}:
        details += " (OAuth 2.0)" if kind == "oauth2" else " (OpenID Connect)"
    if isinstance(scopes, list) and scopes:
        details += "; scopes: " + ", ".join(f"`{scope}`" for scope in scopes)
    return f"`{name}` ({details})"


def _auth_curl_args(requirements: Any, schemes: Any) -> list[str]:
    if not isinstance(requirements, list) or not requirements or not isinstance(requirements[0], dict):
        return []
    import shlex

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
                args.extend(["-H", shlex.quote(f"{key}: YOUR_API_KEY")])
            elif location == "cookie":
                args.extend(["-H", shlex.quote(f"Cookie: {key}=YOUR_API_KEY")])
            elif location == "query":
                args.append("--doc-forge-query-key:" + urlencode({key: "YOUR_API_KEY"}))
        elif kind == "http" and str(scheme.get("scheme", "")).lower() == "bearer":
            args.extend(["-H", shlex.quote("Authorization: Bearer YOUR_TOKEN")])
        elif kind == "http" and str(scheme.get("scheme", "")).lower() == "basic":
            args.extend(["-u", shlex.quote("YOUR_USERNAME:YOUR_PASSWORD")])
        elif kind == "http" and str(scheme.get("scheme", "")).lower() == "digest":
            args.extend(["--digest", "-u", shlex.quote("YOUR_USERNAME:YOUR_PASSWORD")])
        elif kind in {"oauth2", "openIdConnect"}:
            args.extend(["-H", shlex.quote("Authorization: Bearer YOUR_ACCESS_TOKEN")])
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


def _annotate_pages(pages: dict[str, str], document: dict[str, Any], external: list[tuple[str, str]]) -> None:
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
                "Values prefixed with `YOUR_` are synthesized placeholders, not supplied examples. "
                "Replace credential placeholders with your own credentials before running the command."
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
    report = [f"# OpenAPI generation report: {title}", "", f"OpenAPI version: `{version or 'unknown'}`.", ""]
    if external:
        report.extend([
            "The following external references were not fetched or expanded. Their contents are omitted from generated pages.",
            "",
            "| OpenAPI location | External reference |",
            "| --- | --- |",
        ])
        for location, reference in external:
            escaped_reference = reference.replace("|", "\\|")
            report.append(f"| `{location}` | `{escaped_reference}` |")
    else:
        report.append("No unsupported external references were found.")
    pages["reports/openapi-report.md"] = "\n".join(report).rstrip() + "\n"
    index = pages.get("index.md", "").rstrip()
    pages["index.md"] = index + "\n\n## Generation report\n\n[Unsupported references and generation notes](reports/openapi-report.md)\n"


def generate_handbook(spec_path: Path, base_url: str | None = None) -> dict[str, str]:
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
    external = _collect_external_refs(document)
    sanitized = _without_external_refs(document)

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
    _annotate_pages(pages, document, external)
    return pages


__all__ = ["generate_handbook"]
