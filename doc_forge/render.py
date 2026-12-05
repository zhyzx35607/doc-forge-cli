"""Render a folder of Markdown files as a self-contained static handbook."""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import unicodedata
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from markdown_it import MarkdownIt
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import TextLexer, get_lexer_by_name
from pygments.util import ClassNotFound

from doc_forge.localized_handbooks import LocalizedHandbook
from doc_forge.localized_handbooks.theme import LANGUAGE_SWITCHER_CSS, language_switcher
from doc_forge.reader_notes import assets as reader_notes_assets
from doc_forge.reader_notes import panel_html as reader_notes_panel

MARKDOWN_SUFFIXES = {".md", ".markdown", ".mdown"}
STATIC_DIR = "_docforge"


@dataclass
class Page:
    source: Path
    relative: Path
    output: Path
    tokens: list
    title: str = ""
    headings: set[str] = field(default_factory=set)
    body_html: str = ""
    body_text: str = ""


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "pre", "code"}:
            self.hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "pre", "code"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            value = " ".join(data.split())
            if value:
                self.parts.append(value)


def _plain_text(markup: str) -> str:
    parser = _TextExtractor()
    parser.feed(markup)
    return " ".join(parser.parts)


def _slug(text: str) -> str:
    value = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return value or "section"


def _inline_text(token) -> str:
    if not token.children:
        return token.content
    return "".join(child.content for child in token.children if child.type in {"text", "code_inline", "html_inline"})


def _make_markdown() -> MarkdownIt:
    formatter = HtmlFormatter(cssclass="codehilite", nowrap=True)

    def code_highlight(code: str, language: str, _attrs: str) -> str:
        try:
            lexer = get_lexer_by_name(language.strip()) if language.strip() else TextLexer()
        except ClassNotFound:
            lexer = TextLexer()
        return '<pre class="codehilite"><code>' + highlight(code, lexer, formatter) + "</code></pre>"

    md = MarkdownIt("default", {"html": True, "highlight": code_highlight, "linkify": False, "typographer": False})

    def heading_open(tokens, idx, _options, _env):
        token = tokens[idx]
        ident = token.meta.get("slug", "section")
        return f'<{token.tag} id="{html.escape(ident, quote=True)}">'

    def heading_close(tokens, idx, _options, _env):
        token = tokens[idx]
        ident = token.meta.get("slug", "section")
        return f'<a class="heading-anchor" href="#{quote(ident)}" aria-label="Link to this heading">#</a></{token.tag}>'

    md.renderer.rules["heading_open"] = heading_open
    md.renderer.rules["heading_close"] = heading_close
    return md


def _set_heading_ids(tokens: list) -> tuple[str, set[str]]:
    headings: set[str] = set()
    title = ""
    for index, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        inline = tokens[index + 1] if index + 1 < len(tokens) else None
        heading = _inline_text(inline) if inline and inline.type == "inline" else ""
        slug = _slug(heading)
        base = slug
        count = 1
        while slug in headings:
            slug = f"{base}-{count}"
            count += 1
        headings.add(slug)
        token.meta["slug"] = slug
        if index + 2 < len(tokens) and tokens[index + 2].type == "heading_close":
            tokens[index + 2].meta["slug"] = slug
        if token.tag == "h1" and not title:
            title = heading
    return title, headings


def _local_target(href: str, source_page: Path, source_root: Path) -> tuple[Path | None, str, str]:
    parsed = urlsplit(href)
    if parsed.scheme or parsed.netloc or not parsed.path:
        return None, parsed.path, parsed.fragment
    raw_path = unquote(parsed.path)
    if raw_path.startswith("/"):
        target = (source_root / raw_path.lstrip("/")).resolve()
    else:
        target = (source_page.parent / raw_path).resolve()
    try:
        target.relative_to(source_root.resolve())
    except ValueError:
        return None, parsed.path, parsed.fragment
    return target, parsed.path, parsed.fragment


def _rewrite_local_links(tokens: list, page: Page, source_root: Path, output_root: Path, page_by_source: dict[Path, Page], warnings: list[str]) -> None:
    for token in tokens:
        if token.type == "inline" and token.children:
            _rewrite_local_links(token.children, page, source_root, output_root, page_by_source, warnings)

        attr = "src" if token.type == "image" else "href" if token.type == "link_open" else None
        if not attr:
            continue
        href = token.attrGet(attr)
        if not href:
            continue
        parsed = urlsplit(href)
        if parsed.scheme or parsed.netloc:
            continue
        if not parsed.path:
            fragment = unquote(parsed.fragment)
            if fragment and fragment not in page.headings:
                warnings.append(f"{page.relative.as_posix()}: broken heading link: {href}")
            continue

        target, _, fragment = _local_target(href, page.source, source_root)
        if target is None:
            warnings.append(f"{page.relative.as_posix()}: local link escapes the handbook: {href}")
            continue

        if target.is_dir():
            candidate = next((target / name for name in ("index.md", "README.md", "readme.md") if (target / name).is_file()), None)
            if candidate:
                target = candidate.resolve()
            else:
                warnings.append(f"{page.relative.as_posix()}: local link has no page: {href}")
                continue

        if target.suffix.lower() in MARKDOWN_SUFFIXES:
            destination_page = page_by_source.get(target)
            if not destination_page:
                warnings.append(f"{page.relative.as_posix()}: broken local link: {href}")
                continue
            relative_href = Path(os.path.relpath(destination_page.output, page.output.parent)).as_posix()
            if fragment and unquote(fragment) not in destination_page.headings:
                warnings.append(f"{page.relative.as_posix()}: broken heading link: {href}")
        else:
            if not target.is_file():
                warnings.append(f"{page.relative.as_posix()}: broken local link: {href}")
                continue
            asset_output = output_root / target.relative_to(source_root)
            relative_href = Path(os.path.relpath(asset_output, page.output.parent)).as_posix()

        relative_href = quote(relative_href, safe="/@:+-._~")
        token.attrSet(attr, urlunsplit(("", "", relative_href, parsed.query, parsed.fragment)))


def _display_name(path: Path) -> str:
    return path.stem.replace("_", " ").replace("-", " ").strip().title() or "Handbook"


def _nav_tree(pages: list[Page], nav_order: list[str] | None, nav_labels: dict[str, str] | None = None) -> dict:
    order = {PurePosixPath(item).as_posix().lstrip("./"): rank for rank, item in enumerate(nav_order or [])}
    labels = nav_labels or {}
    root: dict = {"folders": {}, "pages": []}
    for page in pages:
        node = root
        parts = page.relative.with_suffix("").parts
        for folder in parts[:-1]:
            node = node["folders"].setdefault(folder, {"folders": {}, "pages": []})
        node["pages"].append(page)

    def rank(page: Page) -> tuple[int, str]:
        key = page.relative.as_posix()
        explicit = order.get(key, order.get(page.relative.with_suffix("").as_posix(), 10**9))
        return explicit, key.casefold()

    def render(node: dict, current: Path, folder_path: tuple[str, ...] = ()) -> str:
        rows = []
        children: list[tuple[tuple[int, str], str, object]] = []
        for page in node["pages"]:
            children.append((rank(page), "page", page))
        for name, folder in node["folders"].items():
            folder_pages = _descendant_pages(folder)
            folder_rank = min((rank(page) for page in folder_pages), default=(10**9, name.casefold()))
            children.append((folder_rank, "folder", (name, folder)))
        for _, kind, item in sorted(children, key=lambda entry: entry[0]):
            if kind == "page":
                page = item
                href = Path(os.path.relpath(page.output, current.parent)).as_posix()
                active = ' aria-current="page"' if page.output == current else ""
                label = labels.get(page.relative.as_posix(), page.title)
                rows.append(f'<li><a href="{quote(href, safe="/@:+-._~")}"{active}>{html.escape(label)}</a></li>')
            else:
                name, folder = item
                relative_folder = "/".join((*folder_path, name))
                label = labels.get(f"folder:{relative_folder}", _display_name(Path(name)))
                rows.append(
                    f'<li class="folder"><span>{html.escape(label)}</span>'
                    f'{render(folder, current, (*folder_path, name))}</li>'
                )
        return "<ul>" + "".join(rows) + "</ul>"

    root["_render"] = lambda _node, current: render(root, current)
    return root


def _descendant_pages(node: dict) -> list[Page]:
    result = list(node["pages"])
    for folder in node["folders"].values():
        result.extend(_descendant_pages(folder))
    return result


def _shell(
    title: str,
    current: Path,
    body: str,
    navigation: str,
    site_root: str,
    notes_panel: str = "",
    release_history_href: str | None = None,
    content_class: str = "",
    language: str = "en",
    language_switcher_html: str = "",
    archive_href: str | None = None,
) -> str:
    search_url = quote(site_root + STATIC_DIR + "/search.html", safe="/@:+-._~")
    archive_url = quote(archive_href or site_root + "handbook.zip", safe="/@:+-._~")
    stylesheet = quote(site_root + STATIC_DIR + "/style.css", safe="/@:+-._~")
    js = quote(site_root + STATIC_DIR + "/app.js", safe="/@:+-._~")
    notes_stylesheet = quote(site_root + STATIC_DIR + "/reader-notes.css", safe="/@:+-._~")
    notes_js = quote(site_root + STATIC_DIR + "/reader-notes.js", safe="/@:+-._~")
    notes_head = f'<link rel="stylesheet" href="{notes_stylesheet}">' if notes_panel else ""
    notes_script = f'<script src="{notes_js}" defer></script>' if notes_panel else ""
    release_history = (
        f'<a href="{quote(release_history_href, safe="/@:+-._~")}">Release history</a>'
        if release_history_href
        else ""
    )
    content_class_attribute = f' class="content {html.escape(content_class, quote=True)}"' if content_class else ' class="content"'
    return f'''<!doctype html>
<html lang="{html.escape(language, quote=True)}">
<head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="{html.escape(title, quote=True)} offline handbook">
  <title>{html.escape(current.stem.replace("-", " ").title() or title)} · {html.escape(title)}</title>
  <link rel="stylesheet" href="{stylesheet}">
  {notes_head}
</head>
<body>
  <header class="topbar"><a class="brand" href="{quote(site_root, safe="/@:+-._~")}">{html.escape(title)}</a><div class="tools">{release_history}<a href="{search_url}">Search</a><a download="handbook.zip" href="{archive_url}">Download ZIP</a>{language_switcher_html}</div></header>
  <div class="layout"><aside class="sidebar"><nav aria-label="Handbook pages">{navigation}</nav></aside>
    <main{content_class_attribute}>{body}<footer><a href="{search_url}">Search this handbook</a><span>Built with Doc Forge</span></footer></main>
  </div>
  {notes_panel}
  <script src="{js}" defer></script>
  {notes_script}
</body></html>'''


def _page_root(output: Path, page_output: Path) -> str:
    depth = len(page_output.parent.relative_to(output).parts)
    return "../" * depth


def _config_order(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    return [str(item).replace("\\", "/") for item in value]


def build_site(
    source: Path,
    output: Path,
    title: str = "Handbook",
    nav_order: list[str] | None = None,
    reader_notes: bool = False,
    language: str = "en",
    page_switchers: dict[str, str] | None = None,
    nav_labels: dict[str, str] | None = None,
    language_css: str = "",
    aggregate_archive: bool = False,
) -> list[str]:
    """Build the handbook and return human-readable local-link warnings."""
    source = Path(source).resolve()
    output = Path(output).resolve()
    if not source.is_dir():
        raise ValueError(f"Markdown source directory does not exist: {source}")
    if source == output or source in output.parents or output in source.parents or output == output.parent:
        raise ValueError("Output directory must be separate from the source handbook")

    markdown_files = sorted((path for path in source.rglob("*") if path.is_file() and path.suffix.lower() in MARKDOWN_SUFFIXES), key=lambda path: path.relative_to(source).as_posix().casefold())
    if not markdown_files:
        raise ValueError(f"No Markdown files found in {source}")

    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    # Copy image and other local assets with the same relative paths as the source.
    for path in source.rglob("*"):
        if not path.is_file() or path.suffix.lower() in MARKDOWN_SUFFIXES:
            continue
        if path.name in {"doc-forge.toml", ".doc-forge-api-reference.json"}:
            continue
        target = output / path.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)

    md = _make_markdown()
    pages: list[Page] = []
    for file in markdown_files:
        relative = file.relative_to(source)
        text = file.read_text(encoding="utf-8")
        tokens = md.parse(text)
        heading_title, headings = _set_heading_ids(tokens)
        page = Page(file, relative, (output / relative).with_suffix(".html"), tokens, heading_title or _display_name(relative), headings)
        pages.append(page)
    page_by_source = {page.source.resolve(): page for page in pages}

    warnings: list[str] = []
    has_release_history = (source / "releases" / "index.md").is_file()
    for page in pages:
        _rewrite_local_links(page.tokens, page, source, output, page_by_source, warnings)
        page.body_html = md.renderer.render(page.tokens, md.options, {})
        page.body_text = _plain_text(page.body_html)

    nav = _nav_tree(pages, _config_order(nav_order), nav_labels)
    # Keep the reader-notes namespace stable when authors add or reorder pages.
    identity = json.dumps([title, source.name], ensure_ascii=False).encode("utf-8")
    handbook_id = hashlib.sha256(identity).hexdigest()[:20]
    for page in pages:
        page.output.parent.mkdir(parents=True, exist_ok=True)
        nav_html = nav["_render"](nav, page.output)
        site_root = _page_root(output, page.output)
        site_title = title or "Handbook"
        notes_panel = (
            reader_notes_panel(handbook_id, site_title, page.relative.with_suffix(".html").as_posix())
            if reader_notes
            else ""
        )
        release_history_href = None
        if has_release_history:
            release_history_href = Path(
                os.path.relpath(output / "releases" / "index.html", page.output.parent)
            ).as_posix()
        content_class = "release-notes" if page.relative.parts[0] == "releases" else ""
        html_page = _shell(
            site_title,
            page.output,
            page.body_html,
            nav_html,
            site_root,
            notes_panel,
            release_history_href,
            content_class,
            language,
            (page_switchers or {}).get(page.relative.as_posix(), ""),
            site_root + ("../" if aggregate_archive else "") + "handbook.zip",
        )
        page.output.write_text(html_page, encoding="utf-8")

    root_index = output / "index.html"
    if not root_index.exists():
        first_page = pages[0].output.relative_to(output).as_posix()
        destination = quote(first_page, safe="/@:+-._~")
        root_index.write_text(
            f'<!doctype html><html lang="{html.escape(language, quote=True)}"><meta charset="utf-8"><meta http-equiv="refresh" content="0; url={destination}">'
            f'<title>{html.escape(title)}</title><a href="{destination}">Open {html.escape(title)}</a></html>',
            encoding="utf-8",
        )

    (output / STATIC_DIR).mkdir(parents=True, exist_ok=True)
    release_history_href = "../releases/index.html" if has_release_history else None
    _write_static(
        output / STATIC_DIR,
        title,
        pages,
        nav,
        reader_notes,
        release_history_href,
        language,
        language_css,
        (page_switchers or {}).get("__docforge_search_page__", ""),
        "../" + ("../" if aggregate_archive else "") + "handbook.zip",
    )
    _write_archive(output)
    return list(dict.fromkeys(warnings))


def build_localized_site(
    source: Path,
    output: Path,
    title: str,
    localization: LocalizedHandbook,
    nav_order: list[str] | None = None,
    reader_notes: bool = False,
) -> list[str]:
    """Build configured locale folders as one site with equivalent-page links."""
    source = Path(source).resolve()
    output = Path(output).resolve()
    if source != localization.source:
        raise ValueError("Localization configuration belongs to a different handbook")
    if source == output or source in output.parents or output in source.parents or output == output.parent:
        raise ValueError("Output directory must be separate from the source handbook")

    markdown_by_locale: dict[str, set[Path]] = {}
    for locale_code, locale in localization.locales.items():
        folder = source / locale.folder
        markdown_by_locale[locale_code] = {
            path.relative_to(folder)
            for path in folder.rglob("*")
            if path.is_file() and path.suffix.lower() in MARKDOWN_SUFFIXES
        }
        configured = {
            relative
            for translations in localization.pages.values()
            if (relative := translations.get(locale_code)) is not None
        }
        if markdown_by_locale[locale_code] != configured:
            raise ValueError(
                f"Every Markdown page in locale '{locale_code}' must have a stable page ID in localization.pages"
            )

    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    locale_labels: dict[str, dict[str, str]] = {}
    for locale_code, locale in localization.locales.items():
        locale_labels[locale_code] = {}
        for page_id, translations in localization.pages.items():
            relative = translations.get(locale_code)
            label = locale.nav_labels.get(page_id)
            if relative is not None and label is not None:
                locale_labels[locale_code][relative.as_posix()] = label
        locale_labels[locale_code].update(
            {key: value for key, value in locale.nav_labels.items() if key.startswith("folder:")}
        )

    locales_for_switcher = {
        code: {"name": locale.name, "lang": locale.lang}
        for code, locale in localization.locales.items()
    }
    warnings: list[str] = []
    for locale_code, locale in localization.locales.items():
        locale_output = output / locale_code
        page_switchers: dict[str, str] = {}
        for page_id, translations in localization.pages.items():
            relative = translations.get(locale_code)
            if relative is None:
                continue
            equivalents: dict[str, str | None] = {}
            current_output = locale_output / relative.with_suffix(".html")
            for target_code in localization.locales:
                target_relative = translations.get(target_code)
                if target_relative is None:
                    equivalents[target_code] = None
                    continue
                target_output = output / target_code / target_relative.with_suffix(".html")
                href = Path(os.path.relpath(target_output, current_output.parent)).as_posix()
                equivalents[target_code] = quote(href, safe="/@:+-._~")
            page_switchers[relative.as_posix()] = language_switcher(
                locale_code, localization.default, locales_for_switcher, equivalents
            )

        search_equivalents = {
            code: Path(os.path.relpath(output / code / STATIC_DIR / "search.html", locale_output / STATIC_DIR)).as_posix()
            for code in localization.locales
        }
        page_switchers["__docforge_search_page__"] = language_switcher(
            locale_code, localization.default, locales_for_switcher, search_equivalents
        )
        warnings.extend(
            build_site(
                source / locale.folder,
                locale_output,
                title,
                nav_order,
                reader_notes,
                locale.lang,
                page_switchers,
                locale_labels[locale_code],
                LANGUAGE_SWITCHER_CSS,
                True,
            )
        )
        (locale_output / "handbook.zip").unlink(missing_ok=True)

    default_locale = localization.locales[localization.default]
    default_index = quote(f"{localization.default}/index.html", safe="/@:+-._~")
    root_index = output / "index.html"
    root_index.write_text(
        f'<!doctype html><html lang="{html.escape(default_locale.lang, quote=True)}"><meta charset="utf-8">'
        f'<meta http-equiv="refresh" content="0; url={default_index}"><title>{html.escape(title)}</title>'
        f'<a href="{default_index}">Open {html.escape(default_locale.name)}</a></html>',
        encoding="utf-8",
    )
    _write_archive(output)
    return list(dict.fromkeys(warnings))


def _write_static(
    static: Path,
    title: str,
    pages: list[Page],
    nav: dict,
    reader_notes: bool = False,
    release_history_href: str | None = None,
    language: str = "en",
    language_css: str = "",
    language_switcher_html: str = "",
    archive_href: str = "",
) -> None:
    css = HtmlFormatter(cssclass="codehilite").get_style_defs(".codehilite")
    release_styles = r'''
.release-notes h1{margin-bottom:.35em}.release-notes h2{margin-top:2em;padding:.65em 0 .35em;border-top:2px solid #e5eaf2;color:#244d76}.release-notes ul{padding-left:1.35em}.release-notes li{padding:.18em 0}.release-notes blockquote{border-left-color:#6f91d1;background:#f2f6ff}.release-notes .release-date{color:#718096;font-size:.92em}
'''
    (static / "style.css").write_text(_STYLE + "\n" + release_styles + "\n" + language_css + "\n" + css, encoding="utf-8")
    (static / "app.js").write_text(_APP_JS, encoding="utf-8")
    if reader_notes:
        for name, data in reader_notes_assets().items():
            (static / name).write_bytes(data)
    index = [[page.title, page.relative.with_suffix(".html").as_posix(), page.body_text] for page in pages]
    index_json = json.dumps(index, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    nav_html = nav["_render"](nav, static / "search.html")
    search_body = f'''<div class="search-panel"><p class="eyebrow">OFFLINE HANDBOOK</p><h1>Search {html.escape(title)}</h1>
      <label for="handbook-search">Search pages, headings, and text</label><input id="handbook-search" type="search" placeholder="Try a phrase…" autocomplete="off" autofocus>
      <p class="search-hint">Search runs locally in your browser. Use quotes or multiple words to narrow results.</p><div id="search-status" aria-live="polite"></div><ol id="search-results" class="search-results"></ol></div>
      <script id="handbook-index" type="application/json">{index_json}</script>'''
    site_root = "../"
    page = _shell(
        title,
        static / "search.html",
        search_body,
        nav_html,
        site_root,
        release_history_href=release_history_href,
        language=language,
        language_switcher_html=language_switcher_html,
        archive_href=archive_href,
    )
    (static / "search.html").write_text(page, encoding="utf-8")


def _write_archive(output: Path) -> None:
    archive = output / "handbook.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=8) as bundle:
        for path in sorted(output.rglob("*")):
            if path.is_file() and path != archive:
                bundle.write(path, path.relative_to(output).as_posix())


_APP_JS = r'''(() => {
  document.querySelectorAll(".content pre.codehilite").forEach(pre => {
    const code = pre.querySelector("code");
    if (!code) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "copy-code";
    button.textContent = "Copy";
    button.setAttribute("aria-label", "Copy code example");
    button.addEventListener("click", async () => {
      const original = button.textContent;
      try {
        if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
        await navigator.clipboard.writeText(code.innerText);
        button.textContent = "Copied";
      } catch (_) {
        const field = document.createElement("textarea");
        field.value = code.innerText;
        field.style.position = "fixed";
        field.style.opacity = "0";
        document.body.append(field);
        field.select();
        const copied = document.execCommand("copy");
        field.remove();
        button.textContent = copied ? "Copied" : "Copy failed";
      }
      window.setTimeout(() => { button.textContent = original; }, 1600);
    });
    pre.append(button);
  });

  const input = document.querySelector("#handbook-search");
  if (!input) return;
  const index = JSON.parse(document.querySelector("#handbook-index").textContent);
  const results = document.querySelector("#search-results");
  const status = document.querySelector("#search-status");
  const query = new URLSearchParams(location.search).get("q") || "";
  input.value = query;

  function search() {
    const raw = input.value.trim().toLocaleLowerCase();
    const terms = raw.replace(/^['"]|['"]$/g, "").split(/\s+/).filter(Boolean);
    results.replaceChildren();
    if (!terms.length) { status.textContent = "Enter a phrase to search the handbook."; return; }
    const matches = index.filter(([, , text]) => {
      const content = text.toLocaleLowerCase();
      return content.includes(raw.replace(/^['"]|['"]$/g, "")) || terms.every(term => content.includes(term));
    }).slice(0, 30);
    status.textContent = `${matches.length}${matches.length === 30 ? "+" : ""} result${matches.length === 1 ? "" : "s"}`;
    for (const [title, path, text] of matches) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = `../${path}`;
      link.textContent = title;
      const snippet = document.createElement("p");
      const lower = text.toLocaleLowerCase();
      const at = lower.indexOf(terms[0]);
      const start = at < 0 ? 0 : Math.max(0, at - 90);
      snippet.textContent = `${start ? "…" : ""}${text.slice(start, start + 220)}${start + 220 < text.length ? "…" : ""}`;
      item.append(link, snippet);
      results.append(item);
    }
    if (!matches.length) status.textContent = "No pages matched. Try a different phrase.";
  }
  input.addEventListener("input", search);
  search();
})();
'''


_STYLE = r'''*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:#f7f8fb;color:#202b3c;font:16px/1.65 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}.topbar{height:64px;display:flex;align-items:center;justify-content:space-between;padding:0 max(24px,calc((100vw - 1380px)/2));background:#fff;border-bottom:1px solid #e5e9f0;position:sticky;top:0;z-index:5}.brand{font-weight:750;color:#172a46;text-decoration:none;font-size:1.08rem}.tools{display:flex;gap:22px}.tools a,.content footer a{color:#315cb9;text-decoration:none;font-weight:600}.tools a:hover,.content a:hover{text-decoration:underline}.layout{max-width:1380px;margin:auto;display:grid;grid-template-columns:260px minmax(0,820px);gap:56px;padding:32px 24px 80px}.sidebar{position:sticky;top:88px;align-self:start;max-height:calc(100vh - 112px);overflow:auto;padding:4px 0 20px}.sidebar nav ul{list-style:none;margin:0;padding-left:14px}.sidebar nav>ul{padding:0}.sidebar li{margin:3px 0}.sidebar a,.sidebar .folder>span{display:block;color:#536176;text-decoration:none;padding:5px 10px;border-radius:7px;font-size:.94rem}.sidebar .folder>span{font-weight:700;color:#293b55;margin-top:12px}.sidebar a[aria-current=page]{background:#e9effb;color:#244d9e;font-weight:650}.content{min-width:0;background:#fff;border:1px solid #e5e9f0;border-radius:14px;padding:52px 64px;box-shadow:0 8px 24px #22334a08}.content h1,.search-panel h1{font-size:2.35rem;line-height:1.18;letter-spacing:-.035em;color:#172a46;margin:0 0 1.2em}.content h2{margin-top:2.2em;padding-top:.6em;border-top:1px solid #edf0f5;font-size:1.55rem;color:#203553}.content h3{margin-top:1.8em;font-size:1.2rem;color:#253d60}.content p,.content li{color:#3f4c5f}.content a{color:#315cb9}.content img{max-width:100%;height:auto;border-radius:8px;box-shadow:0 3px 16px #1b2c451c}.content blockquote{margin:1.4em 0;padding:2px 18px;border-left:3px solid #86a3e2;background:#f6f8fd;color:#56657b}.content pre{overflow:auto;background:#172333;color:#e8edf5;padding:18px 20px;border-radius:9px;line-height:1.5;font-size:.88rem}.content pre.codehilite{position:relative;padding-top:2.8rem}.copy-code{position:absolute;top:8px;right:8px;border:1px solid #617084;border-radius:5px;background:#29394d;color:#fff;padding:3px 10px;font:600 .78rem/1.5 inherit;cursor:pointer}.copy-code:hover{background:#3b506b}.content pre code{font:inherit}.content :not(pre)>code{background:#f0f3f8;color:#a03a52;padding:.15em .4em;border-radius:4px;font-size:.9em}.content table{border-collapse:collapse;display:block;overflow:auto}.content th,.content td{border:1px solid #dfe5ee;padding:8px 12px;text-align:left}.content th{background:#f4f6fa}.heading-anchor{opacity:0;margin-left:8px;text-decoration:none;font-size:.75em;color:#8a9ab2!important}.content h1:hover .heading-anchor,.content h2:hover .heading-anchor,.content h3:hover .heading-anchor{opacity:1}.content footer{border-top:1px solid #e9edf3;margin-top:56px;padding-top:18px;display:flex;justify-content:space-between;color:#8995a5;font-size:.86rem}.search-panel{min-height:420px}.search-panel h1{margin:.2em 0 .8em}.eyebrow{font-size:.75rem;font-weight:750;letter-spacing:.12em;color:#72819a}.search-panel label{display:block;font-size:.92rem;font-weight:650;margin-bottom:8px}.search-panel input{width:100%;height:54px;padding:0 16px;border:1px solid #cad3e0;border-radius:8px;font:inherit;box-shadow:0 2px 8px #24354a0a}.search-panel input:focus{outline:3px solid #cad9fa;border-color:#6488db}.search-hint,#search-status{font-size:.88rem;color:#778398}.search-results{padding-left:24px}.search-results li{margin:20px 0;padding:0 0 16px 6px;border-bottom:1px solid #edf0f5}.search-results a{font-weight:700;color:#315cb9;text-decoration:none}.search-results p{margin:5px 0 0;color:#58677b;font-size:.92rem}@media(max-width:850px){.layout{grid-template-columns:1fr;gap:18px;padding:18px 14px 40px}.sidebar{position:static;max-height:180px;background:#fff;border:1px solid #e5e9f0;border-radius:10px;padding:10px 12px}.sidebar nav>ul{display:flex;gap:4px;overflow:auto}.sidebar .folder{min-width:120px}.sidebar .folder ul{display:none}.content{padding:30px 24px}.content h1,.search-panel h1{font-size:1.9rem}.topbar{padding:0 16px}.tools{gap:12px;font-size:.88rem}}@media(max-width:420px){.brand{max-width:45%;font-size:.95rem}.tools{gap:9px}.content{padding:25px 18px}}'''
