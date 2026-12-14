"""预览并应用 Markdown 文档移动。"""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import unquote, urlsplit

from doc_forge.link_audit import MARKDOWN_SUFFIXES, parse_markdown_links


@dataclass(frozen=True)
class LinkRewrite:
    document: str
    line: int
    old_url: str
    new_url: str


@dataclass(frozen=True)
class _FileUpdate:
    path: Path
    original: bytes
    updated: bytes


@dataclass(frozen=True)
class MovePlan:
    root: Path
    source: Path
    target: Path
    rewrites: tuple[LinkRewrite, ...]
    updates: tuple[_FileUpdate, ...]


_CONFLICT = "目标已存在，请更换目标路径"


def _validate_path(path: Path, root: Path) -> None:
    if not path.is_relative_to(root):
        raise ValueError(f"文件必须位于文档目录内：{path}")
    if path.is_symlink() or path.resolve() != path:
        raise ValueError(f"移动路径不能包含符号链接：{path}")


def _relative_url(raw: str, decoded: str, parent: Path, destination: Path) -> str:
    if Path(os.path.abspath(parent / decoded)) == destination:
        return raw
    original_path = re.split(r"[?#]", raw, maxsplit=1)[0]
    path = Path(os.path.relpath(destination, parent)).as_posix()
    escaped = re.sub(
        r'[\x00- "#%&():<>?\\\[\]`{|}\x7f]', lambda match: f"%{ord(match[0]):02X}", path
    )
    if original_path.endswith("/"):
        escaped += "/"
    return escaped + raw[len(original_path):]


def _rewrite_document(
    text: str, document: Path, source: Path, target: Path, root: Path
) -> tuple[str, list[LinkRewrite]]:
    parent = target.parent if document == source else document.parent
    relative_document = document.relative_to(root).as_posix()
    changes: list[LinkRewrite] = []
    parts: list[str] = []
    cursor = 0
    for link in parse_markdown_links(text):
        if link.start < cursor:
            continue
        parsed = urlsplit(link.url)
        decoded = unquote(parsed.path)
        if parsed.scheme or parsed.netloc or not decoded or decoded.startswith("/"):
            continue
        linked = Path(os.path.abspath(document.parent / decoded))
        if linked == source:
            linked = target
        elif document != source:
            continue
        raw = text[link.start:link.end]
        replacement = _relative_url(raw, decoded, parent, linked)
        if replacement != raw:
            changes.append(LinkRewrite(relative_document, link.line, raw, replacement))
            parts.extend((text[cursor:link.start], replacement))
            cursor = link.end
    parts.append(text[cursor:])
    return "".join(parts), changes


def plan_move(root: Path, source: str | Path, target: str | Path) -> MovePlan:
    """分析移动与链接改写；不创建目录或写入文件。"""
    root = Path(root).resolve()
    source = Path(os.path.abspath(root / source))
    target = Path(os.path.abspath(root / target))
    if not root.is_dir():
        raise ValueError(f"文档目录不存在：{root}")
    _validate_path(source, root)
    if os.path.lexists(target):
        raise ValueError(_CONFLICT)
    _validate_path(target, root)
    if source.suffix.lower() != ".md" or target.suffix.lower() != ".md":
        raise ValueError("源文件和目标文件都必须是 .md Markdown 文件。")
    if not source.is_file():
        raise ValueError(f"源 Markdown 文件不存在或不是普通文件：{source}")
    for parent in target.parents:
        if parent == root:
            break
        if parent.exists() and not parent.is_dir():
            raise ValueError(f"目标路径的上级不是目录：{target}")

    updates: list[_FileUpdate] = []
    rewrites: list[LinkRewrite] = []
    documents = sorted(
        (
            path
            for path in root.rglob("*")
            if path.suffix.lower() in MARKDOWN_SUFFIXES and path.is_file()
        ),
        key=lambda path: path.relative_to(root).as_posix().casefold(),
    )
    for document in documents:
        if document.is_symlink():
            continue
        original = document.read_bytes()
        try:
            text = original.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError(f"Markdown 文档不是有效的 UTF-8 文件：{document}") from error
        updated, changes = _rewrite_document(text, document, source, target, root)
        if changes or document == source:
            updates.append(_FileUpdate(document, original, updated.encode("utf-8")))
            rewrites.extend(changes)
    return MovePlan(root, source, target, tuple(rewrites), tuple(updates))


def render_preview(plan: MovePlan) -> str:
    """列出源路径、目标路径和每一处链接变更。"""
    source = plan.source.relative_to(plan.root).as_posix()
    target = plan.target.relative_to(plan.root).as_posix()
    lines = [f"移动：{source} → {target}", f"将更新 {len(plan.rewrites)} 条链接。"]
    for change in plan.rewrites:
        lines.append(f"{change.document}:{change.line}  {change.old_url} → {change.new_url}")
    return "\n".join(lines)


def _replace(path: Path, content: bytes) -> None:
    stream = NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(content)
        temporary.chmod(path.stat().st_mode)
        temporary.replace(path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def apply_move(plan: MovePlan) -> None:
    """独占创建目标文件；若后续写入失败，则恢复已更新的文档。"""
    _validate_path(plan.target, plan.root)
    for update in plan.updates:
        _validate_path(update.path, plan.root)
        if update.path.read_bytes() != update.original:
            raise ValueError(f"预览后文件已变化，请重新预览：{update.path}")

    moved = next(update for update in plan.updates if update.path == plan.source)
    plan.target.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as rollback:
        try:
            output = plan.target.open("xb")
        except FileExistsError as error:
            raise ValueError(_CONFLICT) from error
        rollback.callback(plan.target.unlink, missing_ok=True)
        with output:
            output.write(moved.updated)
        plan.target.chmod(plan.source.stat().st_mode)
        for update in plan.updates:
            if update.path != plan.source:
                _replace(update.path, update.updated)
                rollback.callback(_replace, update.path, update.original)
        plan.source.unlink()
        rollback.pop_all()


__all__ = ["LinkRewrite", "MovePlan", "apply_move", "plan_move", "render_preview"]
