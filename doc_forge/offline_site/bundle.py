"""校验并打包已经生成的离线阅读站。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

_STATIC_FILES = (
    "_offline_site/offline-site.css",
    "_offline_site/offline-site.js",
    "_offline_site/search-index.js",
)
_SEARCH_ASSIGNMENT = re.compile(r"\A\s*window\.DOC_FORGE_SEARCH\s*=\s*")
_CSS_REFERENCE = re.compile(
    r"(?:url\(\s*(['\"]?)(.*?)\1\s*\)|@import\s+(['\"])(.*?)\3)", re.I | re.S
)


def _css_references(css: str) -> list[str]:
    return [match.group(2) or match.group(4) for match in _CSS_REFERENCE.finditer(css)]


def _srcset_references(value: str) -> list[str]:
    references: list[str] = []
    while value := value.lstrip(", \t\n\r\f"):
        parts = value.split(maxsplit=1)
        reference = parts[0]
        value = parts[1] if len(parts) > 1 else ""
        references.append(reference.rstrip(","))
        if not reference.endswith(","):
            _, _, value = value.partition(",")
    return references


class _DocumentReferences(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.references: list[str] = []
        self.anchors: set[str] = set()
        self._in_style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        for name in ("id", "name"):
            value = attributes.get(name)
            if value:
                self.anchors.add(value)
        for name in ("href", "src", "poster"):
            value = attributes.get(name)
            if value:
                self.references.append(value)
        self.references.extend(_srcset_references(attributes.get("srcset") or ""))
        self.references.extend(_css_references(attributes.get("style") or ""))
        if tag == "style":
            self._in_style = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "style":
            self._in_style = False

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self.references.extend(_css_references(data))

    handle_startendtag = handle_starttag


def _resolve_reference(root: Path, source: str, reference: str) -> tuple[str | None, str]:
    try:
        parsed = urlsplit(reference)
    except ValueError as error:
        raise ValueError(f"无效的本地资源链接：{source} → {reference}（{error}）") from error
    if parsed.scheme.lower() == "file":
        raise ValueError(f"站点包含不可移植的 file: 本地链接，无法离线打包：{source} → {reference}")
    if parsed.scheme or parsed.netloc or not parsed.path:
        return None, unquote(parsed.fragment)

    decoded = unquote(parsed.path)
    if decoded.startswith("/") or "\\" in decoded:
        raise ValueError(f"站点包含非相对链接，无法离线打包：{source} → {reference}")
    source_parent = PurePosixPath(source).parent
    target = (root / Path(source_parent, decoded)).resolve()
    try:
        relative = target.relative_to(root.resolve()).as_posix()
    except ValueError as error:
        raise ValueError(f"站点链接超出输出目录，无法打包：{source} → {reference}") from error
    return relative, unquote(parsed.fragment)


def _validate_site(root: Path) -> set[str]:
    root = root.resolve()
    if not root.is_dir():
        raise ValueError(f"离线站点目录不存在：{root}")
    if any(path.is_symlink() for path in root.rglob("*")):
        raise ValueError("离线站点包含符号链接；请重新生成站点后再打包")

    files = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
    }
    if "index.html" not in files:
        raise ValueError("离线站点缺少首页 index.html；请先运行 site build")
    for static_file in _STATIC_FILES:
        if static_file not in files:
            raise ValueError(f"离线站点缺少必要资源：{static_file}；请重新运行 site build")

    search_path = root / "_offline_site" / "search-index.js"
    search_script = search_path.read_text(encoding="utf-8")
    assignment = _SEARCH_ASSIGNMENT.match(search_script)
    if assignment is None:
        raise ValueError("搜索索引格式无效：_offline_site/search-index.js")
    try:
        payload, end = json.JSONDecoder().raw_decode(search_script, assignment.end())
    except ValueError as error:
        raise ValueError(f"搜索索引无法解析：_offline_site/search-index.js（{error}）") from error
    if re.fullmatch(r"\s*;?\s*", search_script[end:]) is None:
        raise ValueError("搜索索引格式无效：_offline_site/search-index.js")
    pages = payload.get("pages") if isinstance(payload, dict) else None
    if not isinstance(pages, list) or not pages:
        raise ValueError("搜索索引没有可用页面：_offline_site/search-index.js")

    html_documents: dict[str, _DocumentReferences] = {}
    for name in sorted(files):
        if not name.lower().endswith(".html"):
            continue
        parser = _DocumentReferences()
        parser.feed((root / name).read_text(encoding="utf-8"))
        parser.close()
        html_documents[name] = parser

    for entry in pages:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise ValueError("搜索索引中存在无效页面路径：_offline_site/search-index.js")
        target, _ = _resolve_reference(root, "index.html", entry["path"])
        if target not in html_documents:
            raise ValueError(f"搜索索引指向缺失页面：{entry['path']}")
        sections = entry.get("sections")
        if not isinstance(entry.get("title"), str) or not isinstance(sections, list):
            raise ValueError(f"搜索索引中的页面或章节格式无效：{entry['path']}")
        for section in sections:
            if not isinstance(section, dict) or any(
                not isinstance(section.get(key), str) for key in ("id", "title", "text")
            ):
                raise ValueError(f"搜索索引中的章节格式无效：{entry['path']}")
            if section["id"] and section["id"] not in html_documents[target].anchors:
                raise ValueError(f"搜索索引中的章节锚点不存在：{entry['path']}#{section['id']}")

    for name, document in html_documents.items():
        for reference in document.references:
            target, fragment = _resolve_reference(root, name, reference)
            if target is None:
                parsed = urlsplit(reference)
                if (
                    not parsed.scheme
                    and not parsed.netloc
                    and not parsed.path
                    and fragment
                    and fragment not in document.anchors
                ):
                    raise ValueError(f"站点链接中的章节锚点不存在：{name} → {reference}")
                continue
            if target not in files:
                raise ValueError(f"站点缺少被引用的页面或静态资源：{name} → {reference}")
            if fragment and target.lower().endswith(".html"):
                target_document = html_documents.get(target)
                if target_document is None or fragment not in target_document.anchors:
                    raise ValueError(f"站点链接中的章节锚点不存在：{name} → {reference}")

    for name in sorted(files):
        if not name.lower().endswith(".css"):
            continue
        css = (root / name).read_text(encoding="utf-8")
        for reference in _css_references(css):
            target, _ = _resolve_reference(root, name, reference)
            if target is not None and target not in files:
                raise ValueError(f"站点缺少 CSS 引用的静态资源：{name} → {reference}")
    return files


def bundle_offline_site(source: Path, output: Path) -> Path:
    """将已生成的站点复制为目录或 ZIP，并校验打包前后的本地引用。"""
    source = Path(source).resolve()
    requested_output = Path(output)
    if requested_output.is_symlink():
        raise ValueError(f"打包输出不能是符号链接：{requested_output}")
    output = requested_output.resolve()
    if not source.is_dir():
        raise ValueError(f"离线站点目录不存在：{source}")
    if output == source or source in output.parents:
        raise ValueError("打包输出必须放在离线站点目录之外")
    if output.exists():
        raise ValueError(f"打包输出已存在，为避免覆盖已有文件，已停止打包：{output}")

    source_files = _validate_site(source)
    source_manifest = _file_manifest(source, source_files)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{output.name}.", dir=output.parent) as temporary:
        temporary_root = Path(temporary)
        staged = temporary_root / output.name
        if output.suffix.lower() == ".zip":
            with ZipFile(staged, "w", compression=ZIP_DEFLATED) as archive:
                for name in sorted(source_files):
                    archive.write(source / name, arcname=name)
            with ZipFile(staged) as archive:
                broken = archive.testzip()
                if broken:
                    raise ValueError(f"ZIP 校验失败，损坏文件：{broken}")
                if set(archive.namelist()) != source_files:
                    raise ValueError("ZIP 校验失败：压缩包中的文件清单与原站点不一致")
                extracted = temporary_root / "已解压站点"
                archive.extractall(extracted)
            extracted_files = _validate_site(extracted)
            if extracted_files != source_files:
                raise ValueError("ZIP 校验失败：解压后的页面或资源清单不完整")
            if _file_manifest(extracted, extracted_files) != source_manifest:
                raise ValueError("ZIP 校验失败：解压后的搜索索引、页面或静态资源内容不一致")
        else:
            shutil.copytree(source, staged)
            staged_files = _validate_site(staged)
            if staged_files != source_files:
                raise ValueError("站点目录校验失败：复制后的页面或资源清单不完整")
            if _file_manifest(staged, staged_files) != source_manifest:
                raise ValueError("站点目录校验失败：复制后的搜索索引、页面或静态资源内容不一致")
        os.replace(staged, output)
    return output


def _file_manifest(root: Path, files: set[str]) -> dict[str, str]:
    manifest: dict[str, str] = {}
    for name in sorted(files):
        with (root / name).open("rb") as file:
            manifest[name] = hashlib.file_digest(file, "sha256").hexdigest()
    return manifest


__all__ = ["bundle_offline_site"]
