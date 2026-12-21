"""构建可通过 ``file://`` 打开的 Markdown 离线阅读站。

模块只负责把文档转换为静态页面；命令行入口和页面资源由同包的其它模块维护。
生成的页面不请求网络，搜索索引是普通 JavaScript 文件，可直接双击首页使用。
"""

from __future__ import annotations

import html
import re
import shutil
import warnings
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

import tinycss2

from doc_forge.html_export import _document
from doc_forge.render import (
    MARKDOWN_SUFFIXES,
    Page,
    _make_markdown,
    _plain_text,
    _rewrite_local_links,
    _set_heading_ids,
    _local_target,
)
from doc_forge.reading_site import _display_name, _search_script, _sections, _toc, _tree

_ASSET_DIR = Path(__file__).parent / "assets"
_STATIC_DIR = "_offline_site"
_CSS_URL = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.I | re.S)
_CSS_IMPORT = re.compile(r"@import\s+(['\"])(.*?)\1", re.I | re.S)
_URL_ATTRIBUTES = {"href", "xlink:href", "src", "poster"}
_CSS_ATTRIBUTES = {
    "style", "fill", "stroke", "clip-path", "mask", "filter", "marker", "marker-start",
    "marker-mid", "marker-end", "cursor",
}


def _css_references(value: str) -> list[str]:
    return [match[2] for match in _CSS_URL.finditer(value)] + [
        match[2] for match in _CSS_IMPORT.finditer(value)
    ]


class _HtmlResources(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.references: list[str] = []
        self._in_style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        for name in _URL_ATTRIBUTES:
            value = attributes.get(name)
            if value:
                self.references.append(value)
        for candidate in (attributes.get("srcset") or "").split(","):
            reference = candidate.strip().split(maxsplit=1)
            if reference:
                self.references.append(reference[0])
        for name in _CSS_ATTRIBUTES:
            self.references.extend(_css_references(attributes.get(name) or ""))
        if tag == "style":
            self._in_style = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "style":
            self._in_style = False

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self.references.extend(_css_references(data))


class _PrintBody(HTMLParser):
    def __init__(self, page: Page, source_root: Path, targets: dict[Path, str]) -> None:
        super().__init__(convert_charrefs=False)
        self.page = page
        self.source_root = source_root
        self.targets = targets
        self.anchor = targets[page.source.resolve()]
        self.parts: list[str] = []
        self._in_style = False

    def _reference(self, reference: str, source: Path | None = None) -> str:
        parsed = urlsplit(reference)
        if parsed.scheme or parsed.netloc:
            return reference
        if not parsed.path:
            if not parsed.fragment:
                return reference
            anchor = f"{self.anchor}-{unquote(parsed.fragment)}"
            return urlunsplit(("", "", "", parsed.query, quote(anchor)))
        target, _, _ = _local_target(reference, source or self.page.source, self.source_root)
        if target is None:
            return reference
        if target.is_dir():
            target = next(
                (target / name for name in ("index.md", "README.md", "readme.md") if (target / name).is_file()),
                target,
            ).resolve()
        chapter = self.targets.get(target)
        if chapter is not None:
            anchor = f"{chapter}-{unquote(parsed.fragment)}" if parsed.fragment else chapter
            return urlunsplit(("", "", "", parsed.query, quote(anchor)))
        path = quote(target.relative_to(self.source_root).as_posix(), safe="/@:+-._~")
        return urlunsplit(("", "", path, parsed.query, parsed.fragment))

    def _css(self, value: str, source: Path | None = None) -> str:
        return _CSS_URL.sub(
            lambda match: f"url({match[1]}{self._reference(match[2], source)}{match[1]})", value
        )

    def _selectors(self, tokens: list) -> None:
        for token in tokens:
            if token.type == "hash" and token.is_identifier:
                token.value = f"{self.anchor}-{token.value}"
            elif token.type == "function":
                self._selectors(token.arguments)

    def _namespace_rules(self, rules: list) -> None:
        for rule in rules:
            if rule.type == "qualified-rule":
                self._selectors(rule.prelude)
            elif rule.type == "at-rule" and rule.content is not None and rule.lower_at_keyword in {
                "media", "supports", "layer", "container", "document", "starting-style",
            }:
                rule.content = tinycss2.parse_rule_list(rule.content)
                self._namespace_rules(rule.content)

    @staticmethod
    def _import_reference(rule) -> tuple[str, str] | None:
        tokens = [token for token in rule.prelude if token.type not in {"whitespace", "comment"}]
        if not tokens:
            return None
        token = tokens[0]
        if token.type in {"string", "url"}:
            return token.value, tinycss2.serialize(tokens[1:]).strip()
        if token.type != "function" or token.lower_name != "url":
            return None
        arguments = [argument for argument in token.arguments if argument.type not in {"whitespace", "comment"}]
        if len(arguments) != 1 or not hasattr(arguments[0], "value"):
            return None
        return arguments[0].value, tinycss2.serialize(tokens[1:]).strip()

    def _inline_import(self, rule, source: Path, stack: set[Path]) -> str | None:
        parsed = self._import_reference(rule)
        if parsed is None:
            return None
        reference, media = parsed
        target, _, _ = _local_target(reference, source, self.source_root)
        if target is None or not target.is_file() or target.suffix.lower() != ".css":
            return None
        target = target.resolve()
        if target in stack:
            return ""
        css = self._stylesheet(
            target.read_text(encoding="utf-8-sig"), target, stack | {target}
        )
        if media:
            return f"@media {media} {{{css}}}"
        return css

    def _stylesheet(
        self, value: str, source: Path | None = None, stack: set[Path] | None = None
    ) -> str:
        stylesheet_source = (source or self.page.source).resolve()
        active = set(stack or ())
        active.add(stylesheet_source)
        rules = tinycss2.parse_stylesheet(value)
        parts: list[str] = []
        for rule in rules:
            if rule.type == "at-rule" and rule.lower_at_keyword == "import":
                imported = self._inline_import(rule, stylesheet_source, active)
                if imported is not None:
                    parts.append(imported)
                    continue
            self._namespace_rules([rule])
            parts.append(self._css(tinycss2.serialize([rule]), stylesheet_source))
        return "".join(parts)

    def _srcset(self, value: str) -> str:
        candidates: list[str] = []
        while value := value.lstrip(", \t\n\r\f"):
            parts = value.split(maxsplit=1)
            reference = parts[0]
            value = parts[1] if len(parts) > 1 else ""
            descriptor = ""
            if not reference.endswith(","):
                descriptor, _, value = value.partition(",")
            candidate = self._reference(reference.rstrip(","))
            if descriptor.strip():
                candidate += " " + descriptor.strip()
            candidates.append(candidate)
        return ", ".join(candidates)

    def _starttag(self, tag: str, attrs: list[tuple[str, str | None]], closing: str) -> None:
        original = dict(attrs)
        if tag == "link" and (original.get("rel") or "").lower().split() == ["stylesheet"]:
            stylesheet, _, _ = _local_target(
                original.get("href") or "", self.page.source, self.source_root
            )
            if stylesheet is not None and stylesheet.is_file():
                css = self._stylesheet(stylesheet.read_text(encoding="utf-8-sig"), stylesheet)
                css = re.sub(r"</style", r"<\\/style", css, flags=re.I)
                media = html.escape(original.get("media") or "all", quote=True)
                self.parts.append(f'<style media="{media}">{css}</style>')
                return
        attributes: list[str] = []
        for name, value in attrs:
            if value is not None:
                if (name == "id" or (tag == "a" and name == "name")) and value:
                    value = f"{self.anchor}-{value}"
                elif name in {"for", "headers", "aria-labelledby", "aria-describedby", "aria-controls"}:
                    value = " ".join(f"{self.anchor}-{ident}" for ident in value.split())
                elif name in _URL_ATTRIBUTES:
                    value = self._reference(value)
                elif name == "srcset":
                    value = self._srcset(value)
                elif name in _CSS_ATTRIBUTES:
                    value = self._css(value)
                attributes.append(f' {name}="{html.escape(value, quote=True)}"')
            else:
                attributes.append(f" {name}")
        self.parts.append(f"<{tag}{''.join(attributes)}{closing}")
        if tag == "style":
            self._in_style = True

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._starttag(tag, attrs, ">")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._starttag(tag, attrs, " />")

    def handle_endtag(self, tag: str) -> None:
        self.parts.append(f"</{tag}>")
        if tag == "style":
            self._in_style = False

    def handle_data(self, data: str) -> None:
        self.parts.append(self._stylesheet(data) if self._in_style else data)

    def handle_entityref(self, name: str) -> None:
        self.parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        self.parts.append(f"&#{name};")

    def handle_comment(self, data: str) -> None:
        self.parts.append(f"<!--{data}-->")


def _print_manual(pages: list[Page], source: Path, output: Path, title: str, markdown) -> str:
    targets: dict[Path, str] = {}
    for index, page in enumerate(pages, start=1):
        anchor = f"document-{index}"
        targets[page.source.resolve()] = anchor
        targets[source / page.output.relative_to(output)] = anchor
    chapters: list[str] = []
    entries: list[str] = []
    for page in pages:
        parser = _PrintBody(page, source, targets)
        parser.feed(markdown.renderer.render(page.tokens, markdown.options, {}))
        parser.close()
        body = "".join(parser.parts)
        if not any(token.type == "heading_open" and token.tag == "h1" for token in page.tokens):
            body = f"<h1>{html.escape(page.title)}</h1>\n" + body
        chapters.append(f'<section class="manual-chapter" id="{parser.anchor}">\n{body}</section>\n')
        entries.append(f'<li><a href="#{parser.anchor}">{html.escape(page.title)}</a></li>')
    navigation = (
        '<p class="manual-actions"><a href="index.html">返回手册</a></p>\n'
        '<nav class="toc" aria-label="整本手册目录"><h2>目录</h2><ol>'
        + "".join(entries) + "</ol></nav>\n"
    )
    return _document(title, "".join(chapters), navigation, manual=True, bundle_images=True)


def _iter_tokens(tokens: list):
    """Yield tokens recursively, including links/images inside inline tokens."""
    for token in tokens:
        yield token
        if token.children:
            yield from _iter_tokens(token.children)


def _referenced_assets(page: Page, source_root: Path) -> set[Path]:
    """Return local non-Markdown files referenced by a page.

    Only referenced files are copied into the generated site. This keeps unrelated
    source files (for example editor settings or credentials) out of a distributable
    offline bundle while retaining images and linked attachments.
    """
    assets: set[Path] = set()

    def add_references(references: list[str | None], source: Path) -> None:
        for href in references:
            if not href:
                continue
            target, _, _ = _local_target(href, source, source_root)
            if target is None or target.suffix.lower() in MARKDOWN_SUFFIXES or not target.is_file():
                continue
            target = target.resolve()
            if target in assets:
                continue
            assets.add(target)
            if target.suffix.lower() == ".css":
                add_references(
                    _css_references(target.read_text(encoding="utf-8-sig")),
                    target,
                )

    for token in _iter_tokens(page.tokens):
        if token.type in {"html_block", "html_inline"}:
            parser = _HtmlResources()
            parser.feed(token.content)
            parser.close()
            references = parser.references
        else:
            attr = "src" if token.type == "image" else "href" if token.type == "link_open" else None
            references = [token.attrGet(attr)] if attr else []
        add_references(references, page.source)
    return assets


def _copy_referenced_assets(assets: set[Path], source_root: Path, output_root: Path) -> None:
    for asset in assets:
        try:
            relative = asset.relative_to(source_root)
        except ValueError:
            continue
        destination = output_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(asset, destination)


def build_offline_site(source: Path, output: Path, title: str | None = None) -> Path:
    """将 Markdown 目录构建为自包含离线站，返回生成的 ``index.html`` 路径。"""
    source = Path(source).resolve()
    requested_output = Path(output)
    if requested_output.is_symlink():
        raise ValueError(f"输出目录不能是符号链接：{requested_output}")
    output = requested_output.resolve()
    if not source.is_dir():
        raise ValueError(f"Markdown 文档目录不存在：{source}")
    if source == output or source in output.parents or output in source.parents or output == output.parent:
        raise ValueError("输出目录必须与 Markdown 文档目录分开")

    files = sorted(
        (
            path
            for path in source.rglob("*")
            if path.is_file()
            and path.suffix.lower() in MARKDOWN_SUFFIXES
            and ".git" not in path.relative_to(source).parts
        ),
        key=lambda path: path.relative_to(source).as_posix().casefold(),
    )
    if not files:
        raise ValueError(f"目录中没有 Markdown 文档：{source}")
    output_sources: dict[Path, Path] = {}
    output_paths: dict[Path, Path] = {}
    for file in files:
        relative = file.relative_to(source)
        output_relative = relative.with_suffix(".html")
        if relative.parent == Path(".") and relative.stem.casefold() == "index":
            output_relative = Path("index.html")
        previous = output_sources.get(output_relative)
        if previous is not None:
            first = previous.relative_to(source).as_posix()
            second = relative.as_posix()
            raise ValueError(f"文档输出路径冲突：{first} 与 {second} 都将生成 {output_relative.as_posix()}")
        output_sources[output_relative] = file
        output_paths[file] = output_relative

    markdown = _make_markdown("zh")
    pages: list[Page] = []
    for file in files:
        relative = file.relative_to(source)
        output_relative = output_paths[file]
        page_output = output / output_relative
        page = Page(file, relative, page_output, markdown.parse(file.read_text(encoding="utf-8")))
        page.title, page.headings = _set_heading_ids(page.tokens)
        page.title = page.title or _display_name(relative)
        pages.append(page)

    assets: set[Path] = set()
    for page in pages:
        assets.update(_referenced_assets(page, source))
    generated_files = set(output_paths.values()) | {
        Path("index.html"),
        Path(_STATIC_DIR) / "offline-site.css",
        Path(_STATIC_DIR) / "offline-site.js",
        Path(_STATIC_DIR) / "search-index.js",
    }
    occupied_names = {
        relative.parts[0].casefold()
        for relative in generated_files | {asset.relative_to(source) for asset in assets}
    }
    print_relative = Path("print.html")
    print_number = 1
    while print_relative.name.casefold() in occupied_names:
        print_number += 1
        print_relative = Path(f"print-{print_number}.html")
    generated_files.add(print_relative)
    collisions = sorted(
        (
            asset.relative_to(source)
            for asset in assets
            if any(
                asset.relative_to(source) == generated
                or generated in asset.relative_to(source).parents
                for generated in generated_files
            )
        ),
        key=lambda path: path.as_posix(),
    )
    if collisions:
        names = "、".join(path.as_posix() for path in collisions)
        raise ValueError(f"静态资源与生成页面或站点文件路径冲突：{names}")

    site_title = title or source.name.replace("-", " ").replace("_", " ").strip() or "离线文档"
    print_markup = _print_manual(pages, source, output, site_title, markdown)
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    _copy_referenced_assets(assets, source, output)
    (output / print_relative).write_text(print_markup, encoding="utf-8")

    page_by_source = {page.source.resolve(): page for page in pages}
    link_warnings: list[str] = []
    for page in pages:
        _rewrite_local_links(page.tokens, page, source, output, page_by_source, link_warnings, "zh")
        page.body_html = markdown.renderer.render(page.tokens, markdown.options, {})
        page.body_text = _plain_text(page.body_html, include_code=True)
        page._sections = _sections(page, markdown)  # type: ignore[attr-defined]

    # 根目录 index.md（或 index.markdown）直接作为首页；无 index 时补一个目录页。
    root_index = next(
        (p for p in pages if p.relative.parent == Path(".") and p.relative.stem.casefold() == "index"),
        None,
    )
    if root_index is None:
        index_output = output / "index.html"
        page = Page(
            source / "index.md",
            Path("index.md"),
            index_output,
            [],
            title="文档目录",
            headings=set(),
            body_html="<h1>文档目录</h1><p>请选择左侧文档开始阅读。</p>",
            body_text="文档目录",
        )
        page._sections = [{"id": "", "title": "文档目录", "text": "文档目录"}]  # type: ignore[attr-defined]
        pages.insert(0, page)
    else:
        index_output = root_index.output
    template = (_ASSET_DIR / "template.html").read_text(encoding="utf-8")
    for page in pages:
        page.output.parent.mkdir(parents=True, exist_ok=True)
        prefix = "../" * len(page.output.parent.relative_to(output).parts)
        rendered = template
        replacements = {
            "{{TITLE}}": html.escape(page.title),
            "{{SITE_TITLE}}": html.escape(site_title),
            "{{CONTENT}}": page.body_html,
            "{{TREE}}": _tree(pages, page.output, output),
            "{{TOC}}": _toc(page),
            "{{ASSET_PREFIX}}": prefix or "./",
            "{{PRINT_HREF}}": html.escape(f"{prefix or './'}{print_relative.as_posix()}", quote=True),
        }
        rendered = re.sub(
            r"\{\{(?:TITLE|SITE_TITLE|CONTENT|TREE|TOC|ASSET_PREFIX|PRINT_HREF)\}\}",
            lambda match: replacements[match[0]],
            rendered,
        )
        page.output.write_text(rendered, encoding="utf-8")

    static = output / _STATIC_DIR
    static.mkdir(parents=True, exist_ok=True)
    for name in ("offline-site.css", "offline-site.js"):
        shutil.copy2(_ASSET_DIR / name, static / name)
    (static / "search-index.js").write_text(_search_script(pages, output), encoding="utf-8")
    for warning in dict.fromkeys(link_warnings):
        warnings.warn(warning, UserWarning, stacklevel=2)
    return index_output


__all__ = ["build_offline_site"]
