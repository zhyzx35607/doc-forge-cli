"""Build an offline, progress-tracking checklist handbook from Markdown."""

from __future__ import annotations

import hashlib
import html
import json
import re
from importlib.resources import files
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from markdown_it.token import Token
from pygments.formatters import HtmlFormatter

from doc_forge.render import _inline_text, _make_markdown, _set_heading_ids

_TASK_MARKER = re.compile(r"^\s*\[([ xX])\](?:\s+|$)")


def _task_text(inline: Token) -> str:
    if not inline.children:
        return ""
    return " ".join(
        child.content.strip()
        for child in inline.children
        if child.type in {"text", "code_inline", "image"} and child.content.strip()
    )


def _add_tasks(tokens: list[Token]) -> tuple[int, dict[str, str]]:
    """Turn Markdown checkbox markers into labeled inputs and return counts."""
    heading_stack: list[tuple[int, int, str]] = []
    all_sections: dict[str, str] = {"unsectioned": "未分章清单"}
    used_sections: set[str] = set()
    task_number = 0

    for index, token in enumerate(tokens):
        # Heading scopes end when the Markdown container that held them ends.
        # Token levels expose this for blockquotes, lists, and other nesting.
        while heading_stack and heading_stack[-1][0] > token.level:
            heading_stack.pop()
        if token.type == "heading_open":
            level = int(token.tag[1:])
            while (
                heading_stack
                and heading_stack[-1][0] == token.level
                and heading_stack[-1][1] >= level
            ):
                heading_stack.pop()
            slug = token.meta.get("slug", "section")
            following = tokens[index + 1] if index + 1 < len(tokens) else None
            if following and following.type == "inline":
                all_sections[slug] = _inline_text(following) or "章节"
            heading_stack.append((token.level, level, slug))
            continue

        if token.type != "list_item_open":
            continue

        # Only inspect this list item's own first paragraph. Otherwise a task
        # nested under an ordinary parent item could be mistaken for the parent.
        inline = None
        for candidate_index in range(index + 1, len(tokens)):
            candidate = tokens[candidate_index]
            if candidate.type == "list_item_close" and candidate.level == token.level:
                break
            if candidate.level != token.level + 1:
                continue
            if candidate.type == "paragraph_open":
                following = tokens[candidate_index + 1] if candidate_index + 1 < len(tokens) else None
                if following and following.type == "inline" and following.level == token.level + 2:
                    inline = following
            # A list item's first paragraph contains its task marker. Later
            # blocks and paragraphs are content, even when they start with one.
            break
        if inline is None or not inline.children:
            continue

        first = inline.children[0]
        match = _TASK_MARKER.match(inline.content)
        if first.type != "text" or not match:
            continue
        text_match = _TASK_MARKER.match(first.content)
        if not text_match:
            continue

        first.content = first.content[text_match.end() :]
        if not first.content:
            inline.children.pop(0)
        task_number += 1
        task_id = f"task-{task_number:06d}"
        section_ids = [slug for _, _, slug in heading_stack] or ["unsectioned"]
        used_sections.update(section_ids)
        token.meta["checklist-sections"] = section_ids
        checked = " checked" if match.group(1).lower() == "x" else ""
        label = _task_text(inline) or f"任务 {task_number}"
        input_html = (
            f'<label class="task-label" data-task-label="{task_id}">'
            f'<input class="task-checkbox" type="checkbox" data-task-id="{task_id}" '
            f'data-section-ids="{html.escape(json.dumps(section_ids), quote=True)}" '
            f'aria-label="{html.escape(label, quote=True)}"{checked}>'
            '<span class="task-label-text">'
        )
        inline.children.insert(0, Token("html_inline", "", 0, content=input_html))
        inline.children.append(Token("html_inline", "", 0, content="</span></label>"))
        token.attrSet("class", "checklist-list-item")
        token.attrSet("data-task-row", task_id)

    sections = {key: value for key, value in all_sections.items() if key in used_sections}
    return task_number, sections


def _copy_images(tokens: list[Token], source: Path, output: Path) -> None:
    """Copy local images into the output and prevent external image requests."""
    for token in tokens:
        if token.children:
            _copy_images(token.children, source, output)
        if token.type != "image":
            continue

        href = token.attrGet("src") or ""
        parsed = urlsplit(href)
        alt = token.content or "图片"
        if parsed.scheme == "data":
            continue
        if parsed.scheme or parsed.netloc:
            token.type = "html_inline"
            token.tag = ""
            token.attrs = {}
            token.content = f'<span class="remote-image-note">[未离线打包的图片：{html.escape(alt)}]</span>'
            token.children = None
            continue
        if not parsed.path:
            raise ValueError(f"Markdown 图片缺少本地路径：{href}")

        image = (source.parent / unquote(parsed.path)).resolve()
        if not image.is_file():
            raise ValueError(f"找不到 Markdown 图片：{href}")

        content = image.read_bytes()
        digest = hashlib.sha256(content).hexdigest()[:20]
        name = digest + image.suffix.lower()
        assets = output / "assets"
        assets.mkdir(parents=True, exist_ok=True)
        destination = assets / name
        if not destination.exists():
            destination.write_bytes(content)
        token.attrSet("src", urlunsplit(("", "", quote(f"assets/{name}", safe="/-._~"), "", parsed.fragment)))


def _title_for(source: Path, title: str | None, tokens: list[Token]) -> str:
    if title is not None:
        if not title.strip():
            raise ValueError("手册标题不能为空")
        return title.strip()
    for index, token in enumerate(tokens[:-1]):
        if token.type == "heading_open" and token.tag == "h1" and tokens[index + 1].type == "inline":
            text = _inline_text(tokens[index + 1]).strip()
            if text:
                return text
    return source.stem.replace("_", " ").replace("-", " ").strip() or "离线操作手册"


def _toc_html(headings: list[tuple[str, str]]) -> str:
    if not headings:
        return ""
    items = "".join(
        f'<li><a href="#{quote(slug, safe="-._~")}">{html.escape(label)}</a></li>'
        for slug, label in headings
    )
    return f'<nav class="chapter-toc" aria-label="章节目录"><h2>章节目录</h2><ol>{items}</ol></nav>'


def build_checklist_handbook(source: Path, output: Path, title: str | None = None) -> Path:
    """Generate an offline checklist handbook and return its ``index.html``."""
    source, output = Path(source).resolve(), Path(output).resolve()
    if not source.is_file():
        raise ValueError(f"Markdown 清单文件不存在：{source}")
    if source.suffix.lower() not in {".md", ".markdown", ".mdown"}:
        raise ValueError("清单来源必须是 Markdown 文件（.md、.markdown 或 .mdown）")
    if output.exists() and not output.is_dir():
        raise ValueError(f"手册输出位置必须是目录：{output}")

    source_text = source.read_text(encoding="utf-8-sig")
    md = _make_markdown(locale="zh")
    tokens = md.parse(source_text)
    source_title, _ = _set_heading_ids(tokens)
    page_title = _title_for(source, title if title is not None else source_title or None, tokens)
    headings: list[tuple[str, str]] = []
    for index, token in enumerate(tokens[:-1]):
        if token.type == "heading_open" and tokens[index + 1].type == "inline":
            headings.append((token.meta.get("slug", "section"), _inline_text(tokens[index + 1])))

    task_count, sections = _add_tasks(tokens)
    if task_count == 0:
        raise ValueError("Markdown 中没有可执行的任务清单，请使用 `- [ ] 任务` 或 `- [x] 已完成任务`")
    _copy_images(tokens, source, output)

    for token in tokens:
        if token.type == "heading_close":
            slug = token.meta.get("slug", "section")
            if slug in sections:
                token.meta["section-progress"] = slug

    def render_heading_close(all_tokens, idx, _options, _env):
        token = all_tokens[idx]
        ident = token.meta.get("slug", "section")
        progress = token.meta.get("section-progress")
        badge = (
            f'<span class="section-progress" data-section-progress="{html.escape(progress, quote=True)}" '
            'aria-label="本章完成进度">0 / 0 项</span>'
            if progress
            else ""
        )
        return f'{badge}<a class="heading-anchor" href="#{quote(ident)}" aria-label="跳转到此标题">#</a></{token.tag}>\n'

    md.renderer.rules["heading_close"] = render_heading_close
    body = md.renderer.render(tokens, md.options, {})
    # The identity represents the Markdown content, not its path or byte-level
    # encoding. ``utf-8-sig`` and text-mode newline handling above normalize a
    # BOM and CRLF/LF differences so copies of the same handbook can share
    # progress files across common editors and operating systems.
    document_id = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
    unsectioned_progress = (
        '<p class="unsectioned-progress" data-section-progress="unsectioned" '
        'data-section-label="未分章清单">未分章清单 0 / 0 项</p>'
        if "unsectioned" in sections
        else ""
    )
    has_body_h1 = any(token.type == "heading_open" and token.tag == "h1" for token in tokens)
    title_element = "<p class=\"handbook-title\">" if has_body_h1 else "<h1 class=\"handbook-title\">"
    title_end = "</p>" if has_body_h1 else "</h1>"
    toc = _toc_html(headings)
    document = f'''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#f4f6f8">
  <title>{html.escape(page_title)}</title>
  <link rel="stylesheet" href="_docforge/checklist-handbook.css">
  <link rel="stylesheet" href="_docforge/code.css">
  <script src="_docforge/checklist-handbook.js" defer></script>
</head>
<body>
  <header class="page-header">
    <p class="eyebrow">Doc Forge · 离线操作手册</p>
    {title_element}{html.escape(page_title)}{title_end}
    <p class="storage-note">勾选进度仅保存在本机当前浏览器的本地存储中，不会上传或同步。需要换浏览器或设备时，请导出进度 JSON 并在另一份相同手册中导入。</p>
  </header>
  <div class="handbook-layout">
    <aside class="handbook-sidebar">
      {toc or '<p class="toc-empty">本文档没有章节标题。</p>'}
    </aside>
    <main>
      <section class="progress-panel" aria-label="清单进度操作">
        <div class="progress-overview">
          <p id="progress-summary" aria-live="polite" aria-atomic="true">已完成 0 / {task_count} 项（0%）</p>
          <progress id="overall-progress" max="{task_count}" value="0" aria-label="全部任务完成进度"></progress>
        </div>
        {unsectioned_progress}
        <div class="progress-actions">
          <button id="show-incomplete" type="button" aria-pressed="false">只看未完成</button>
          <button id="clear-progress" type="button">清空进度</button>
          <button id="export-progress" type="button">导出进度</button>
          <label class="button-like" for="import-progress">导入进度</label>
          <input id="import-progress" class="visually-hidden" type="file" accept="application/json,.json" aria-label="选择进度 JSON 文件">
          <button id="print-handbook" type="button">打印 / 另存为 PDF</button>
        </div>
        <p id="progress-status" class="progress-status" role="status" aria-live="polite"></p>
      </section>
      <article id="checklist-handbook" data-handbook-id="{document_id}">
        {body}
      </article>
    </main>
  </div>
</body>
</html>
'''

    output.mkdir(parents=True, exist_ok=True)
    theme = output / "_docforge"
    theme.mkdir(parents=True, exist_ok=True)
    package = files(__package__)
    for name in ("checklist-handbook.css", "checklist-handbook.js"):
        (theme / name).write_text(package.joinpath(name).read_text(encoding="utf-8"), encoding="utf-8")
    (theme / "code.css").write_text(HtmlFormatter().get_style_defs(".codehilite"), encoding="utf-8")
    handbook = output / "index.html"
    handbook.write_text(document, encoding="utf-8")
    return handbook


__all__ = ["build_checklist_handbook"]
