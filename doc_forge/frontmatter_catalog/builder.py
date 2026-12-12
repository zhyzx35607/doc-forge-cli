"""Generate a local HTML catalog from Markdown documents and their metadata."""

from __future__ import annotations

import html
import json
import os
import re
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

import yaml

from doc_forge.render import MARKDOWN_SUFFIXES

_FRONT_MATTER_START = "---"
_TITLE_HEADING = re.compile(r"^\s{0,3}#\s+(.+?)\s*#*\s*$", re.MULTILINE)
_MARKDOWN_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_MARKDOWN_IMAGE_REF = re.compile(r"!?\[([^\]]*)\]\[[^]]*\]")
_MARKDOWN_LINK_REF = re.compile(r"!?\[([^\]]*)\]\s*\[[^]]*\]")
_MARKDOWN_DECORATION = re.compile(r"(?:[*_~`]{1,3})(.+?)(?:[*_~`]{1,3})")
_FENCED_CODE = re.compile(r"^\s*(```+|~~~+).*?^\s*\1\s*$", re.MULTILINE | re.DOTALL)
_HTML_TAG = re.compile(r"<[^>]+>")
_WHITESPACE = re.compile(r"\s+")


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _plain_text(value: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(value)
        parser.close()
        value = " ".join(parser.parts)
    except Exception:
        pass
    value = _MARKDOWN_LINK.sub(r"\1", value)
    value = _MARKDOWN_LINK_REF.sub(r"\1", value)
    value = _MARKDOWN_IMAGE_REF.sub(r"\1", value)
    value = _HTML_TAG.sub(" ", value)
    value = _MARKDOWN_DECORATION.sub(r"\1", value)
    value = re.sub(r"^\s{0,3}#{1,6}\s*", "", value, flags=re.MULTILINE)
    value = re.sub(r"^\s*>\s?", "", value, flags=re.MULTILINE)
    value = re.sub(r"^\s*(?:[-+*]|\d+[.)])\s+", "", value, flags=re.MULTILINE)
    return _WHITESPACE.sub(" ", html.unescape(value)).strip()


def _split_front_matter(content: str) -> tuple[dict, str]:
    content = content.removeprefix("\ufeff")
    lines = content.splitlines(keepends=True)
    if not lines or lines[0].strip() != _FRONT_MATTER_START:
        return {}, content

    closing_index = next(
        (index for index, line in enumerate(lines[1:], start=1) if line.strip() in {"---", "..."}),
        None,
    )
    if closing_index is None:
        return {}, content

    raw_metadata = "".join(lines[1:closing_index])
    body = "".join(lines[closing_index + 1 :])
    try:
        metadata = yaml.safe_load(raw_metadata)
    except yaml.YAMLError:
        metadata = None
    return (metadata if isinstance(metadata, dict) else {}), body


def _first_value(metadata: dict, keys: tuple[str, ...]) -> object:
    for key in keys:
        value = metadata.get(key)
        if value is not None and value != "":
            return value
    return None


def _as_text(value: object) -> str:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if value is None:
        return ""
    return str(value).strip()


def _as_date(value: object) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return _as_text(value)


def _as_tags(value: object) -> list[str]:
    if value is None:
        return []
    values = value if isinstance(value, (list, tuple, set)) else [value]
    tags: list[str] = []
    seen: set[str] = set()
    for item in values:
        tag = _as_text(item)
        if tag and tag.casefold() not in seen:
            seen.add(tag.casefold())
            tags.append(tag)
    return tags


def _display_title(metadata: dict, body: str, relative: Path) -> str:
    configured = _first_value(metadata, ("title",))
    if configured is not None:
        return _as_text(configured)
    heading = _TITLE_HEADING.search(body)
    if heading:
        return _plain_text(heading.group(1))
    return relative.stem.replace("_", " ").replace("-", " ").strip() or relative.stem


def _description(metadata: dict, body: str) -> str:
    configured = _first_value(metadata, ("description", "summary", "excerpt"))
    if configured is not None:
        return _plain_text(_as_text(configured))
    for paragraph in re.split(r"\n\s*\n", body):
        text = _plain_text(paragraph)
        if text:
            return text[:280]
    return ""


def _document_record(path: Path, source: Path, output: Path) -> dict[str, object]:
    relative = path.relative_to(source)
    raw = path.read_text(encoding="utf-8-sig")
    metadata, body = _split_front_matter(raw)
    body_without_code = _FENCED_CODE.sub(" ", body)
    searchable_text = _plain_text(body)
    tags_value = _first_value(metadata, ("tags", "tag"))
    category_value = _first_value(metadata, ("category", "categories"))
    if isinstance(category_value, (list, tuple)):
        category_value = " / ".join(_as_text(item) for item in category_value if _as_text(item))
    relative_link = Path(os.path.relpath(path, output.parent)).as_posix()
    return {
        "title": _display_title(metadata, body_without_code, relative),
        "href": quote(relative_link, safe="/@:+-._~"),
        "path": relative.as_posix(),
        "date": _as_date(_first_value(metadata, ("date", "published", "created"))),
        "category": _as_text(category_value) or "未分类",
        "tags": _as_tags(tags_value),
        "description": _description(metadata, body_without_code),
        "text": searchable_text,
    }


def _catalog_html(site_title: str, records: list[dict[str, object]]) -> str:
    payload = json.dumps(records, ensure_ascii=False, separators=(",", ":"))
    payload = (
        payload.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    escaped_title = html.escape(site_title)
    return f'''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escaped_title} · Markdown 文档目录</title>
  <style>
    :root {{ color-scheme: light; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; color: #243247; background: #f4f7fb; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; min-height: 100vh; }}
    header {{ padding: 30px 22px 26px; color: #fff; background: linear-gradient(120deg, #234d74, #397f8c); }}
    .header-inner, main {{ width: min(100% - 32px, 1080px); margin: 0 auto; }}
    header h1 {{ margin: 0; font-size: clamp(1.6rem, 3vw, 2.2rem); }}
    header p {{ margin: 8px 0 0; color: #e3f0f4; }}
    main {{ padding: 24px 0 56px; }}
    .filters {{ display: grid; grid-template-columns: minmax(220px, 1fr) minmax(180px, 260px); gap: 12px; margin-bottom: 18px; }}
    input, select {{ width: 100%; min-height: 46px; border: 1px solid #cbd5e1; border-radius: 9px; padding: 10px 13px; background: #fff; color: inherit; font: inherit; }}
    input:focus, select:focus {{ outline: 3px solid #b9d9e4; border-color: #397f8c; }}
    .result-count {{ margin: 0 0 12px; color: #617186; font-size: .94rem; }}
    #results {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr)); gap: 14px; }}
    .card {{ min-width: 0; padding: 18px; border: 1px solid #dce4ed; border-radius: 11px; background: #fff; box-shadow: 0 2px 8px #18334a0a; }}
    .card h2 {{ margin: 0 0 8px; font-size: 1.15rem; line-height: 1.4; }}
    .card h2 a {{ color: #205d82; text-decoration: none; overflow-wrap: anywhere; }}
    .card h2 a:hover {{ text-decoration: underline; }}
    .meta {{ display: flex; flex-wrap: wrap; gap: 6px 12px; margin-bottom: 10px; color: #65758a; font-size: .86rem; }}
    .description {{ margin: 0 0 14px; color: #39495d; line-height: 1.6; overflow-wrap: anywhere; }}
    .tags {{ display: flex; flex-wrap: wrap; gap: 6px; margin: 0; padding: 0; list-style: none; }}
    .tags li {{ border-radius: 999px; padding: 3px 9px; color: #315a75; background: #e8f2f5; font-size: .8rem; }}
    .empty {{ grid-column: 1 / -1; padding: 30px 18px; border: 1px dashed #bdc9d6; border-radius: 11px; color: #617186; text-align: center; background: #fff; }}
    @media (max-width: 620px) {{ .filters {{ grid-template-columns: 1fr; }} header {{ padding: 24px 0; }} }}
  </style>
</head>
<body>
  <header><div class="header-inner"><h1>{escaped_title}</h1><p>浏览、搜索和筛选本地 Markdown 文档</p></div></header>
  <main>
    <section class="filters" aria-label="文档筛选">
      <label><span class="visually-hidden">关键词搜索</span><input id="search" type="search" placeholder="搜索标题、正文、分类或标签…" autocomplete="off"></label>
      <label><span class="visually-hidden">按标签筛选</span><select id="tag-filter"><option value="">所有标签</option></select></label>
    </section>
    <p class="result-count" id="result-count" aria-live="polite"></p>
    <section id="results" aria-label="Markdown 文档列表" aria-live="polite"></section>
  </main>
  <script type="application/json" id="catalog-data">{payload}</script>
  <script>
    (() => {{
      const documents = JSON.parse(document.getElementById("catalog-data").textContent);
      const search = document.getElementById("search");
      const tagFilter = document.getElementById("tag-filter");
      const results = document.getElementById("results");
      const resultCount = document.getElementById("result-count");
      const tags = [...new Set(documents.flatMap((document) => document.tags))]
        .sort((left, right) => left.localeCompare(right, "zh-CN"));

      for (const tag of tags) {{
        const option = document.createElement("option");
        option.value = tag;
        option.textContent = tag;
        tagFilter.append(option);
      }}

      function render() {{
        const keyword = search.value.trim().toLocaleLowerCase();
        const selectedTag = tagFilter.value;
        const matching = documents.filter((document) => {{
          const searchable = [document.title, document.path, document.category, document.date,
            document.description, document.tags.join(" "), document.text].join(" ").toLocaleLowerCase();
          return (!keyword || searchable.includes(keyword)) &&
            (!selectedTag || document.tags.includes(selectedTag));
        }});
        resultCount.textContent = `显示 ${{matching.length}} / ${{documents.length}} 篇文档`;
        results.replaceChildren();
        if (!matching.length) {{
          const empty = document.createElement("p");
          empty.className = "empty";
          empty.textContent = "没有找到符合条件的文档。";
          results.append(empty);
          return;
        }}
        for (const entry of matching) {{
          const card = document.createElement("article");
          card.className = "card";
          const heading = document.createElement("h2");
          const link = document.createElement("a");
          link.href = entry.href;
          link.target = "_blank";
          link.rel = "noopener";
          link.setAttribute("data-doc-link", entry.path);
          link.textContent = entry.title;
          heading.append(link);
          card.append(heading);

          const meta = document.createElement("div");
          meta.className = "meta";
          for (const value of [entry.category, entry.date || "未注明日期"]) {{
            const item = document.createElement("span");
            item.textContent = value;
            meta.append(item);
          }}
          card.append(meta);

          if (entry.description) {{
            const description = document.createElement("p");
            description.className = "description";
            description.textContent = entry.description;
            card.append(description);
          }}
          if (entry.tags.length) {{
            const list = document.createElement("ul");
            list.className = "tags";
            for (const tag of entry.tags) {{
              const item = document.createElement("li");
              item.textContent = tag;
              list.append(item);
            }}
            card.append(list);
          }}
          results.append(card);
        }}
      }}

      search.addEventListener("input", render);
      tagFilter.addEventListener("change", render);
      render();
    }})();
  </script>
</body>
</html>
'''


def build_catalog(source: Path, output: Path, title: str | None = None) -> Path:
    """Build an offline Markdown catalog at ``output`` and return its path.

    ``output`` is the target HTML file. The generated catalog embeds its
    metadata and search index in that file, while each result links relatively
    back to its source Markdown file.
    """
    source = Path(source).resolve()
    output = Path(output).resolve()
    if not source.is_dir():
        raise ValueError(f"Markdown 文档目录不存在：{source}")
    if source in output.parents:
        raise ValueError("输出 HTML 必须位于 Markdown 文档目录之外")
    if output.exists() and output.is_dir():
        raise ValueError(f"输出路径必须是 HTML 文件，不能是目录：{output}")

    markdown_files = sorted(
        (
            path
            for path in source.rglob("*")
            if path.is_file()
            and not path.is_symlink()
            and path.suffix.lower() in MARKDOWN_SUFFIXES
            and ".git" not in path.relative_to(source).parts
        ),
        key=lambda path: path.relative_to(source).as_posix().casefold(),
    )
    if not markdown_files:
        raise ValueError(f"目录中没有 Markdown 文档：{source}")

    records = [_document_record(path, source, output) for path in markdown_files]
    records.sort(key=lambda record: (str(record["title"]).casefold(), str(record["path"]).casefold()))
    site_title = title or source.name.replace("-", " ").replace("_", " ").strip() or "Markdown 文档目录"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(_catalog_html(site_title, records), encoding="utf-8")
    return output


__all__ = ["build_catalog"]
