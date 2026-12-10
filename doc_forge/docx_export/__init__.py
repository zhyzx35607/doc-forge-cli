"""Export Markdown files as editable Word documents."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote, urlsplit

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.image.exceptions import (
    InvalidImageStreamError,
    UnrecognizedImageError,
    UnexpectedEndOfFileError,
)
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from markdown_it import MarkdownIt


_MAX_IMAGE_WIDTH = Inches(6.25)
_MAX_IMAGE_HEIGHT = Inches(9.5)


def _set_east_asian_font(font, name: str) -> None:
    font.name = name
    properties = font._element.get_or_add_rPr()
    fonts = properties.rFonts
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        properties.insert(0, fonts)
    fonts.set(qn("w:eastAsia"), name)


def _set_run_fonts(run, name: str) -> None:
    run.font.name = name
    run_properties = run._element.get_or_add_rPr()
    fonts = run_properties.rFonts
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        run_properties.insert(0, fonts)
    fonts.set(qn("w:eastAsia"), name)


def _formatting_run(paragraph, text: str, marks: set[str], link: str | None = None) -> None:
    if link is None:
        run = paragraph.add_run(text)
    else:
        relationship_id = paragraph.part.relate_to(
            link,
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
            is_external=True,
        )
        hyperlink = OxmlElement("w:hyperlink")
        hyperlink.set(qn("r:id"), relationship_id)
        run_element = OxmlElement("w:r")
        run_properties = OxmlElement("w:rPr")
        color = OxmlElement("w:color")
        color.set(qn("w:val"), "0563C1")
        run_properties.append(color)
        underline = OxmlElement("w:u")
        underline.set(qn("w:val"), "single")
        run_properties.append(underline)
        run_element.append(run_properties)
        text_element = OxmlElement("w:t")
        text_element.text = text
        if text[:1].isspace() or text[-1:].isspace():
            text_element.set(qn("xml:space"), "preserve")
        run_element.append(text_element)
        hyperlink.append(run_element)
        paragraph._p.append(hyperlink)
        run = None

    if run is not None:
        if "strong" in marks:
            run.bold = True
        if "em" in marks:
            run.italic = True
        if "strike" in marks:
            run.font.strike = True
        if "code" in marks:
            _set_run_fonts(run, "Consolas")
            run.font.size = Pt(9)
    elif marks:
        properties = hyperlink.find(qn("w:r")).find(qn("w:rPr"))
        for mark, element_name in (("strong", "b"), ("em", "i"), ("strike", "strike")):
            if mark in marks:
                properties.append(OxmlElement(f"w:{element_name}"))
        if "code" in marks:
            fonts = OxmlElement("w:rFonts")
            fonts.set(qn("w:ascii"), "Consolas")
            fonts.set(qn("w:hAnsi"), "Consolas")
            properties.append(fonts)


def _image_path(source_dir: Path, src: str) -> Path:
    parsed = urlsplit(src)
    if parsed.scheme and parsed.scheme.lower() != "file":
        raise ValueError(f"DOCX 仅支持嵌入本地图片：{src}")
    if parsed.netloc not in {"", "localhost"}:
        raise ValueError(f"不支持网络路径图片：{src}")
    decoded_path = unquote(parsed.path)
    path = Path(decoded_path) if parsed.scheme else source_dir / decoded_path
    path = path.resolve()
    if not path.is_file():
        raise ValueError(f"图片文件不存在：{path}")
    return path


def _append_image(paragraph, source_dir: Path, token) -> None:
    src = token.attrGet("src") or ""
    path = _image_path(source_dir, src)
    try:
        image = paragraph.add_run().add_picture(str(path))
        scale = min(
            1,
            _MAX_IMAGE_WIDTH / image.width,
            _MAX_IMAGE_HEIGHT / image.height,
        )
        if scale < 1:
            image.width = int(image.width * scale)
            image.height = int(image.height * scale)
    except (
        OSError,
        ValueError,
        InvalidImageStreamError,
        UnrecognizedImageError,
        UnexpectedEndOfFileError,
    ) as error:
        raise ValueError(f"无法读取图片文件：{path}") from error
    alt = token.content.strip()
    if alt:
        image._inline.docPr.set("descr", alt)


def _append_inline(paragraph, token, source_dir: Path, bold: bool = False) -> None:
    marks: list[set[str]] = [set()]
    links: list[str | None] = []
    openings = {"strong_open": "strong", "em_open": "em", "s_open": "strike"}
    closings = {"strong_close", "em_close", "s_close"}

    for child in token.children or []:
        if child.type in openings:
            current = set(marks[-1])
            current.add(openings[child.type])
            marks.append(current)
        elif child.type in closings:
            if len(marks) > 1:
                marks.pop()
        elif child.type == "link_open":
            links.append(child.attrGet("href"))
        elif child.type == "link_close":
            if links:
                links.pop()
        elif child.type == "text":
            current = set(marks[-1])
            if bold:
                current.add("strong")
            _formatting_run(paragraph, child.content, current, links[-1] if links else None)
        elif child.type == "code_inline":
            current = set(marks[-1]) | {"code"}
            if bold:
                current.add("strong")
            _formatting_run(paragraph, child.content, current, links[-1] if links else None)
        elif child.type == "image":
            _append_image(paragraph, source_dir, child)
        elif child.type == "softbreak":
            paragraph.add_run(" ")
        elif child.type == "hardbreak":
            paragraph.add_run().add_break()
        elif child.type == "html_inline" and child.content:
            _formatting_run(paragraph, child.content, set(marks[-1]))


def _list_style(list_types: list[str]) -> str:
    kind = "Number" if list_types[-1] == "ordered_list_open" else "Bullet"
    level = min(len(list_types), 3)
    suffix = f" {level}" if level > 1 else ""
    return f"List {kind}{suffix}"


def _set_cell_shading(cell, color: str) -> None:
    properties = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), color)
    properties.append(shading)


def _add_code(document, content: str) -> None:
    for line in content.rstrip("\n").split("\n") or [""]:
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.left_indent = Inches(0.25)
        paragraph.paragraph_format.right_indent = Inches(0.15)
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.paragraph_format.keep_together = True
        properties = paragraph._p.get_or_add_pPr()
        shading = OxmlElement("w:shd")
        shading.set(qn("w:fill"), "F2F4F7")
        properties.append(shading)
        run = paragraph.add_run(line or " ")
        _set_run_fonts(run, "Consolas")
        run.font.size = Pt(9)


def _add_table(document, tokens: list, start: int, source_dir: Path) -> int:
    rows: list[list[tuple[object, bool]]] = []
    row: list[tuple[object, bool]] = []
    cell_token = None
    header = False
    index = start + 1

    while index < len(tokens) and tokens[index].type != "table_close":
        token = tokens[index]
        if token.type == "tr_open":
            row = []
        elif token.type == "th_open":
            header = True
            cell_token = None
        elif token.type == "td_open":
            header = False
            cell_token = None
        elif token.type == "inline" and cell_token is None:
            cell_token = token
        elif token.type in {"th_close", "td_close"}:
            row.append((cell_token, header))
            cell_token = None
        elif token.type == "tr_close":
            rows.append(row)
        index += 1

    if rows:
        column_count = max(len(row_cells) for row_cells in rows)
        table = document.add_table(rows=len(rows), cols=column_count)
        table.style = "Table Grid"
        for row_index, row_cells in enumerate(rows):
            row_properties = table.rows[row_index]._tr.get_or_add_trPr()
            row_properties.append(OxmlElement("w:cantSplit"))
            if row_index == 0:
                repeat_header = OxmlElement("w:tblHeader")
                repeat_header.set(qn("w:val"), "true")
                row_properties.append(repeat_header)
            for column_index, (cell_token, is_header) in enumerate(row_cells):
                cell = table.cell(row_index, column_index)
                if is_header:
                    _set_cell_shading(cell, "E8EEF7")
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                if cell_token is not None:
                    _append_inline(cell.paragraphs[0], cell_token, source_dir, bold=is_header)
    return index


def _inline_text(token) -> str:
    parts = []
    for child in token.children or []:
        if child.type in {"text", "code_inline"}:
            parts.append(child.content)
        elif child.type == "image":
            parts.append(child.content)
        elif child.type in {"softbreak", "hardbreak"}:
            parts.append(" ")
    return "".join(parts).strip()


def _heading_tokens(tokens: list) -> list[tuple[int, str]]:
    headings = []
    for index, token in enumerate(tokens):
        if token.type == "heading_open" and index + 1 < len(tokens):
            inline = tokens[index + 1]
            if inline.type == "inline":
                headings.append((int(token.tag[1]), _inline_text(inline)))
    return headings


def _add_bookmark(paragraph, bookmark_id: int, name: str) -> None:
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(bookmark_id))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(bookmark_id))
    paragraph._p.insert(1 if paragraph._p.pPr is not None else 0, start)
    paragraph._p.append(end)


def _add_internal_link(paragraph, text: str, bookmark: str) -> None:
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("w:anchor"), bookmark)
    run = OxmlElement("w:r")
    properties = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    properties.append(color)
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    properties.append(underline)
    run.append(properties)
    value = OxmlElement("w:t")
    value.text = text
    run.append(value)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def _add_toc(document, headings: list[tuple[int, str]]) -> None:
    entries = [(index, level, label) for index, (level, label) in enumerate(headings) if label]
    if not entries:
        return

    title = document.add_paragraph()
    title.paragraph_format.keep_with_next = True
    title_run = title.add_run("目录")
    _set_run_fonts(title_run, "微软雅黑")
    title_run.bold = True
    title_run.font.size = Pt(18)

    for entry_index, (heading_index, level, label) in enumerate(entries):
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.left_indent = Inches(0.22 * (level - 1))
        paragraph.paragraph_format.space_after = Pt(3)
        if entry_index == 0:
            begin_run = OxmlElement("w:r")
            begin = OxmlElement("w:fldChar")
            begin.set(qn("w:fldCharType"), "begin")
            begin_run.append(begin)
            paragraph._p.append(begin_run)

            instruction_run = OxmlElement("w:r")
            instruction = OxmlElement("w:instrText")
            instruction.set(qn("xml:space"), "preserve")
            instruction.text = ' TOC \\o "1-6" \\h \\z \\u '
            instruction_run.append(instruction)
            paragraph._p.append(instruction_run)

            separate_run = OxmlElement("w:r")
            separate = OxmlElement("w:fldChar")
            separate.set(qn("w:fldCharType"), "separate")
            separate_run.append(separate)
            paragraph._p.append(separate_run)

        _add_internal_link(paragraph, label, f"docforge_heading_{heading_index + 1}")
        if entry_index == len(entries) - 1:
            end_run = OxmlElement("w:r")
            end = OxmlElement("w:fldChar")
            end.set(qn("w:fldCharType"), "end")
            end_run.append(end)
            paragraph._p.append(end_run)

    settings = document.settings._element
    update_fields = settings.find(qn("w:updateFields"))
    if update_fields is None:
        update_fields = OxmlElement("w:updateFields")
        compatibility = settings.find(qn("w:compat"))
        if compatibility is None:
            settings.append(update_fields)
        else:
            settings.insert(settings.index(compatibility), update_fields)
    update_fields.set(qn("w:val"), "true")


def _add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.add_run("第 ")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "1"
    run.append(text)
    field.append(run)
    paragraph._p.append(field)
    paragraph.add_run(" 页")


def _configure_document(document, document_title: str, header: str | None) -> None:
    section = document.sections[0]
    section.page_width = Inches(8.27)
    section.page_height = Inches(11.69)
    section.top_margin = Inches(0.8)
    section.bottom_margin = Inches(0.8)
    section.left_margin = Inches(0.9)
    section.right_margin = Inches(0.9)
    section.header_distance = Inches(0.35)
    section.footer_distance = Inches(0.35)

    normal = document.styles["Normal"]
    _set_east_asian_font(normal.font, "宋体")
    normal.font.size = Pt(11)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.25
    normal.paragraph_format.widow_control = True

    heading_sizes = {1: 20, 2: 16, 3: 14, 4: 12, 5: 11, 6: 11}
    for level, size in heading_sizes.items():
        style = document.styles[f"Heading {level}"]
        _set_east_asian_font(style.font, "微软雅黑")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(31, 56, 100)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.keep_together = True
        style.paragraph_format.widow_control = True
        style.paragraph_format.space_before = Pt(16 if level < 3 else 10)
        style.paragraph_format.space_after = Pt(6)
        # Each top-level section starts at the top of a page.  Word ignores
        # this on a document's first paragraph, so a leading title does not
        # create a blank page; later H1 chapters remain easy to review.
        if level == 1:
            style.paragraph_format.page_break_before = True

    header_paragraph = section.header.paragraphs[0]
    header_paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    header_run = header_paragraph.add_run(header if header is not None else document_title)
    _set_run_fonts(header_run, "微软雅黑")
    header_run.font.size = Pt(9)
    header_run.font.color.rgb = RGBColor(100, 100, 100)

    footer = section.footer.paragraphs[0]
    _add_page_number(footer)
    for run in footer.runs:
        run.font.size = Pt(9)
        _set_run_fonts(run, "宋体")


def export_docx(
    source: Path,
    output: Path,
    title: str | None = None,
    *,
    toc: bool = False,
    header: str | None = None,
) -> Path:
    """Convert a UTF-8 Markdown file to an editable DOCX document."""
    source = Path(source).expanduser().resolve()
    output = Path(output).expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"Markdown 文件不存在：{source}")
    if source.suffix.lower() not in {".md", ".markdown", ".mdown"}:
        raise ValueError("DOCX 源文件必须是 Markdown 文件")
    if source == output:
        raise ValueError("DOCX 输出文件不能覆盖 Markdown 源文件")
    if output.suffix.lower() != ".docx":
        raise ValueError("DOCX 输出文件名必须以 .docx 结尾")
    if title is not None and not title.strip():
        raise ValueError("--title 不能为空")
    if header is not None and not header.strip():
        raise ValueError("页眉内容不能为空")

    markdown = source.read_text(encoding="utf-8")
    tokens = MarkdownIt("default", {"html": False, "linkify": False}).parse(markdown)
    headings = _heading_tokens(tokens)
    first_heading = next((label for level, label in headings if level == 1), None)
    document_title = (title.strip() if title else None) or first_heading or source.stem
    document = Document()
    _configure_document(document, document_title, header)
    if toc and headings:
        _add_toc(document, headings)

    list_types: list[str] = []
    quote_depth = 0
    pending_style: str | None = None
    heading_index = 0
    source_dir = source.resolve().parent
    index = 0

    while index < len(tokens):
        token = tokens[index]
        if token.type == "heading_open":
            pending_style = f"Heading {token.tag[1:]}"
        elif token.type == "paragraph_open":
            if list_types:
                pending_style = _list_style(list_types)
            elif quote_depth:
                pending_style = "Quote"
            else:
                pending_style = None
        elif token.type == "inline":
            paragraph = document.add_paragraph(style=pending_style)
            paragraph.paragraph_format.widow_control = True
            _append_inline(paragraph, token, source_dir)
            if pending_style and pending_style.startswith("Heading "):
                _add_bookmark(paragraph, heading_index + 1, f"docforge_heading_{heading_index + 1}")
                heading_index += 1
            pending_style = None
        elif token.type in {"fence", "code_block"}:
            _add_code(document, token.content)
        elif token.type in {"bullet_list_open", "ordered_list_open"}:
            list_types.append(token.type)
        elif token.type in {"bullet_list_close", "ordered_list_close"}:
            if list_types:
                list_types.pop()
        elif token.type == "blockquote_open":
            quote_depth += 1
        elif token.type == "blockquote_close":
            quote_depth = max(0, quote_depth - 1)
        elif token.type == "table_open":
            index = _add_table(document, tokens, index, source_dir)
        elif token.type == "hr":
            document.add_paragraph("―")
        index += 1

    document.core_properties.title = document_title
    output.parent.mkdir(parents=True, exist_ok=True)
    document.save(output)
    return output
