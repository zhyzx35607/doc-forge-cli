"""检查并导出保留原始相对引用的 Markdown 离线资源包。"""

from __future__ import annotations

import errno
import os
import re
import secrets
import shutil
import stat
import tempfile
import zipfile
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import BinaryIO
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

from doc_forge.render import MARKDOWN_SUFFIXES


@dataclass(frozen=True)
class BundleFile:
    """已验证文件的归档路径与原始字节快照。"""

    path: str
    data: bytes


@dataclass(frozen=True)
class BundleReference:
    """未能打包的引用及其中文原因。"""

    source: str
    target: str
    reason: str


@dataclass(frozen=True)
class BundlePlan:
    """检查结果；写入阶段不再读取任何源文件。"""

    root: Path
    documents: tuple[BundleFile, ...]
    images: tuple[BundleFile, ...]
    missing: tuple[BundleReference, ...]
    rejected: tuple[BundleReference, ...]
    omitted_links: tuple[BundleReference, ...]

    @property
    def complete(self) -> bool:
        return not self.missing and not self.rejected


class _HTMLImages(HTMLParser):
    def __init__(self, images: list[str], links: list[str], srcsets: list[str]) -> None:
        super().__init__(convert_charrefs=True)
        self.images = images
        self.links = links
        self.srcsets = srcsets
        self.raw_text_tag: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.raw_text_tag is not None:
            return
        if tag in {"script", "style"}:
            self.raw_text_tag = tag
            return
        attributes: dict[str, str | None] = {}
        for name, value in attrs:
            attributes.setdefault(name, value)
        if tag in {"img", "source"} and "srcset" in attributes:
            self.srcsets.append(attributes["srcset"] or "")
        if tag == "img":
            self.images.append(attributes.get("src") or "")
        elif tag == "a" and "href" in attributes:
            self.links.append(attributes["href"] or "")

    def handle_endtag(self, tag: str) -> None:
        if tag == self.raw_text_tag:
            self.raw_text_tag = None

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def _absolute(path: Path) -> Path:
    return Path(os.path.abspath(path))


def _archive_name(path: str) -> str:
    pure = PurePosixPath(path)
    if (
        not path
        or pure.is_absolute()
        or pure.as_posix() != path
        or any(part in {".", ".."} for part in pure.parts)
        or "\\" in path
        or ":" in path
        or any(ord(character) < 32 or ord(character) == 127 for character in path)
    ):
        raise ValueError(f"归档文件路径不安全：{path}")
    return path


def _inside(path: Path, root: Path) -> bool:
    return path.is_relative_to(root)


def _references(text: str) -> tuple[list[str], list[str], list[str]]:
    markdown = MarkdownIt("default", {"html": True})
    markdown.validateLink = lambda target: True
    pending = list(reversed(markdown.parse(text)))
    images: list[str] = []
    links: list[str] = []
    srcsets: list[str] = []
    parser = _HTMLImages(images, links, srcsets)
    while pending:
        token = pending.pop()
        if token.type == "image":
            if parser.raw_text_tag is None:
                images.append(token.attrGet("src") or "")
            continue
        if token.children:
            pending.extend(reversed(token.children))
        if token.type == "link_open" and parser.raw_text_tag is None:
            links.append(token.attrGet("href") or "")
        elif token.type in {"html_inline", "html_block"}:
            parser.feed(token.content)
    parser.close()
    return images, links, srcsets


def _local_path(target: str, document: Path, root: Path) -> tuple[Path | None, str | None]:
    try:
        parsed = urlsplit(target)
    except ValueError:
        return None, "引用地址格式无效"
    if re.match(r"^[A-Za-z]:", target) or target.startswith("\\"):
        return None, "不允许使用绝对本地路径"
    if parsed.scheme.lower() == "file":
        return None, "不允许使用 file: 本地文件地址"
    if parsed.scheme or parsed.netloc:
        return None, None
    try:
        decoded = unquote(parsed.path, errors="strict")
    except UnicodeError:
        return None, "本地路径编码无效"
    if not decoded:
        return None, "引用未指定本地文件路径"
    if Path(decoded).is_absolute() or PureWindowsPath(decoded).drive:
        return None, "不允许使用绝对本地路径"
    if "\\" in decoded or any(ord(character) < 32 or ord(character) == 127 for character in decoded):
        return None, "本地路径包含不安全字符"
    candidate = _absolute(document.parent / decoded)
    if not _inside(candidate, root):
        return None, "本地路径超出指定根目录"
    try:
        _archive_name(candidate.relative_to(root).as_posix())
    except ValueError:
        return None, "本地路径不能安全地存入归档"
    return candidate, None


def _resolved_file(path: Path, root: Path) -> tuple[Path | None, str | None]:
    try:
        resolved = path.resolve()
        if not _inside(resolved, root):
            return None, "符号链接的真实目标超出指定根目录"
        if not resolved.is_file():
            return None, None
    except (OSError, RuntimeError, ValueError):
        return None, "无法安全解析本地文件路径"
    return resolved, None


def _require_descriptors(*, writing: bool = False) -> None:
    required = {os.open}
    if writing:
        required.update({os.mkdir, os.stat, os.unlink, os.rename, os.link})
    if (
        os.name != "posix"
        or not all(hasattr(os, flag) for flag in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK"))
        or not required.issubset(os.supports_dir_fd)
        or writing and not {os.stat, os.link}.issubset(os.supports_follow_symlinks)
    ):
        raise ValueError("当前平台不支持固定目录描述符与禁止跟随符号链接，无法安全处理离线资源包")


@contextmanager
def _directory_descriptor(path: Path, *, create: bool = False) -> Iterator[int]:
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    descriptor = os.open(path.anchor, flags)
    try:
        for component in path.parts[1:]:
            if create:
                try:
                    os.mkdir(component, dir_fd=descriptor)
                except FileExistsError:
                    pass
            child = os.open(component, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        yield descriptor
    finally:
        os.close(descriptor)


def _snapshot(path: Path, root: Path, root_descriptor: int) -> tuple[bytes | None, str | None]:
    resolved, reason = _resolved_file(path, root)
    if resolved is None:
        return None, reason
    parent_descriptor = os.dup(root_descriptor)
    try:
        relative = resolved.relative_to(root)
        for component in relative.parts[:-1]:
            child = os.open(
                component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_descriptor
            )
            os.close(parent_descriptor)
            parent_descriptor = child
        descriptor = os.open(
            relative.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent_descriptor
        )
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                return None, None
            with os.fdopen(descriptor, "rb", closefd=False) as stream:
                return stream.read(), None
        finally:
            os.close(descriptor)
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError):
        return None, "无法通过固定根目录安全读取本地文件"
    finally:
        os.close(parent_descriptor)


def inspect_bundle(sources: Iterable[Path], *, root: Path) -> BundlePlan:
    """只检查选定文档与实际图片引用，并封存根内文件的原始字节。"""
    _require_descriptors()
    lexical_root = _absolute(Path(root))
    try:
        resolved_root = lexical_root.resolve()
        if not resolved_root.is_dir():
            raise ValueError("指定根目录不存在或不是目录")
    except (OSError, RuntimeError) as error:
        raise ValueError("无法读取指定根目录") from error

    try:
        with _directory_descriptor(resolved_root) as root_descriptor:
            return _inspect_files(sources, lexical_root, resolved_root, root_descriptor)
    except (NotImplementedError, TypeError) as error:
        raise ValueError("当前平台不支持固定目录描述符，无法安全读取源文件") from error
    except OSError as error:
        raise ValueError("无法安全打开指定根目录") from error


def _inspect_files(
    sources: Iterable[Path], lexical_root: Path, resolved_root: Path, root_descriptor: int
) -> BundlePlan:
    documents: dict[str, BundleFile] = {}
    document_paths: dict[str, Path] = {}
    images: dict[str, BundleFile] = {}
    missing: list[BundleReference] = []
    rejected: list[BundleReference] = []
    omitted: list[BundleReference] = []
    pending_links: list[tuple[str, Path, str]] = []

    for source in sources:
        source_path = Path(source)
        document = _absolute(source_path if source_path.is_absolute() else lexical_root / source_path)
        if not _inside(document, lexical_root):
            raise ValueError(f"Markdown 文档超出指定根目录：{source}")
        name = _archive_name(document.relative_to(lexical_root).as_posix())
        if document.suffix.lower() not in MARKDOWN_SUFFIXES:
            raise ValueError(f"输入文件不是 Markdown 文档：{name}")
        if name in documents:
            continue
        data, reason = _snapshot(document, resolved_root, root_descriptor)
        if reason:
            raise ValueError(f"Markdown 文档被拒绝：{name}；{reason}")
        if data is None:
            raise ValueError(f"Markdown 文档不存在或不是普通文件：{name}")
        try:
            data.decode("utf-8-sig")
        except UnicodeError as error:
            raise ValueError(f"Markdown 文档不是有效的 UTF-8 文本：{name}") from error
        documents[name] = BundleFile(name, data)
        document_paths[name] = document

    if not documents:
        raise ValueError("至少需要指定一份 Markdown 文档")

    for name, document in document_paths.items():
        image_targets, link_targets, srcsets = _references(documents[name].data.decode("utf-8-sig"))
        rejected.extend(
            BundleReference(name, target, "暂不支持 HTML srcset 图片引用，无法确认离线资源完整性")
            for target in srcsets
        )
        pending_links.extend((name, document, target) for target in link_targets)
        for target in image_targets:
            candidate, reason = _local_path(target, document, lexical_root)
            reference = BundleReference(name, target, reason or "外部图片未打包，不访问网络或读取外部地址")
            if candidate is None:
                (rejected if reason else omitted).append(reference)
                continue
            image_name = candidate.relative_to(lexical_root).as_posix()
            if image_name in documents or image_name in images:
                continue
            data, reason = _snapshot(candidate, resolved_root, root_descriptor)
            if reason:
                rejected.append(BundleReference(name, target, reason))
                continue
            if data is None:
                missing.append(BundleReference(name, target, "本地图片缺失或目标不是普通文件"))
                continue
            images[image_name] = BundleFile(image_name, data)

    included = documents.keys() | images.keys()
    for source_name, document, target in pending_links:
        if not target or target.startswith("#"):
            continue
        candidate, reason = _local_path(target, document, lexical_root)
        if candidate is not None:
            name = candidate.relative_to(lexical_root).as_posix()
            if name in included:
                continue
            resolved, file_reason = _resolved_file(candidate, resolved_root)
            if file_reason:
                reason = f"{file_reason}，链接未打包"
            elif resolved is None:
                reason = "本地链接目标缺失或不是普通文件，未打包"
            else:
                reason = "正文链接目标未打包；仅收集指定文档与实际图片，不递归收集文档或附件"
        elif reason:
            reason = f"{reason}，链接未打包"
        else:
            reason = "外部链接未打包，不访问网络或读取外部地址"
        omitted.append(BundleReference(source_name, target, reason))

    return BundlePlan(
        resolved_root,
        tuple(documents.values()),
        tuple(images.values()),
        tuple(dict.fromkeys(missing)),
        tuple(dict.fromkeys(rejected)),
        tuple(dict.fromkeys(omitted)),
    )


def _output_path(output: Path) -> Path:
    lexical = _absolute(Path(output))
    try:
        if not lexical.name:
            raise ValueError("输出路径不能是目录")
        return lexical.parent.resolve() / lexical.name
    except (OSError, RuntimeError) as error:
        raise ValueError("无法安全解析 ZIP 输出路径") from error


def _check_output(plan: BundlePlan, destination: Path, descriptor: int) -> None:
    try:
        status = os.stat(destination.name, dir_fd=descriptor, follow_symlinks=False)
    except FileNotFoundError:
        return
    if stat.S_ISLNK(status.st_mode):
        raise ValueError("输出路径不能是符号链接")
    if stat.S_ISDIR(status.st_mode):
        raise ValueError("输出路径不能是目录")
    if not stat.S_ISREG(status.st_mode):
        raise ValueError("输出路径不是普通文件")
    if _inside(destination, plan.root):
        raise ValueError("输出不能覆盖根目录内已有的源文件")


@contextmanager
def _temporary_zip(descriptor: int, prefix: str) -> Iterator[tuple[str, BinaryIO]]:
    for attempt in range(100):
        name = f"{prefix}{secrets.token_hex(12)}.zip"
        try:
            temporary = os.open(
                name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=descriptor
            )
        except FileExistsError:
            continue
        break
    else:
        raise ValueError("无法创建唯一的 ZIP 临时文件")
    try:
        with os.fdopen(temporary, "w+b", closefd=False) as stream:
            yield name, stream
    finally:
        os.close(temporary)
        try:
            os.unlink(name, dir_fd=descriptor)
        except FileNotFoundError:
            pass


def _install_archive(
    plan: BundlePlan,
    source: str,
    source_descriptor: int,
    destination: Path,
    destination_descriptor: int,
) -> None:
    _check_output(plan, destination, destination_descriptor)
    if _inside(destination, plan.root):
        os.link(
            source,
            destination.name,
            src_dir_fd=source_descriptor,
            dst_dir_fd=destination_descriptor,
            follow_symlinks=False,
        )
    else:
        os.replace(
            source, destination.name, src_dir_fd=source_descriptor, dst_dir_fd=destination_descriptor
        )


def write_bundle(plan: BundlePlan, output: Path) -> Path:
    """仅将检查阶段的字节快照写成 ZIP，失败时保留原有输出。"""
    if not plan.complete:
        raise ValueError("存在缺失或被拒绝的本地图片，不能生成离线资源包")
    _require_descriptors(writing=True)
    destination = _output_path(output)
    files = (*plan.documents, *plan.images)
    names: set[str] = set()
    for entry in files:
        name = _archive_name(entry.path)
        if name in names:
            raise ValueError(f"资源包内存在重复文件路径：{name}")
        if not isinstance(entry.data, bytes):
            raise ValueError(f"资源包文件缺少原始字节快照：{name}")
        names.add(name)

    try:
        with _directory_descriptor(destination.parent, create=True) as destination_descriptor:
            _check_output(plan, destination, destination_descriptor)
            temporary_root = Path(tempfile.gettempdir()).resolve()
            with _directory_descriptor(temporary_root) as temporary_descriptor:
                with _temporary_zip(temporary_descriptor, "doc-forge-offline-") as (temporary, stream):
                    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                        for entry in files:
                            info = zipfile.ZipInfo(entry.path)
                            info.create_system = 3
                            info.external_attr = (stat.S_IFREG | 0o644) << 16
                            info.compress_type = zipfile.ZIP_DEFLATED
                            archive.writestr(info, entry.data)
                    stream.flush()
                    try:
                        _install_archive(
                            plan, temporary, temporary_descriptor, destination, destination_descriptor
                        )
                    except OSError as error:
                        if error.errno != errno.EXDEV:
                            raise
                        with _temporary_zip(destination_descriptor, ".doc-forge-offline-") as (
                            transfer, transfer_stream
                        ):
                            stream.seek(0)
                            shutil.copyfileobj(stream, transfer_stream)
                            transfer_stream.flush()
                            _install_archive(
                                plan, transfer, destination_descriptor, destination, destination_descriptor
                            )
    except (NotImplementedError, TypeError) as error:
        raise ValueError("当前平台不支持固定目录描述符，无法安全替换 ZIP 输出") from error
    except OSError as error:
        raise ValueError("无法写入或原子替换 ZIP 输出文件") from error
    return destination


__all__ = ["BundleFile", "BundleReference", "BundlePlan", "inspect_bundle", "write_bundle"]
