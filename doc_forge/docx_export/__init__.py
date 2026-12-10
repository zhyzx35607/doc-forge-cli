"""Export a Markdown file as an editable Word document."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
from markdown_it import MarkdownIt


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
        run.bold = "strong" in marks
        run.italic = "em" in marks
        run.font.strike = "strike" in marks
        if "code" in marks:
            run.font.name = "Courier New"
            run.font.size = Pt(9)
    elif marks:
        properties = hyperlink.find(qn("w:r"))
        run_properties = properties.find(qn("w:rPr"))
        for mark, element_name in (("strong", "b"), ("em", "i"), ("strike", "strike")):
            if mark in marks:
                run_properties.append(OxmlElement(f"w:{element_name}"))
        if "code" in marks:
            fonts = OxmlElement("w:rFonts")
            fonts.set(qn("w:ascii"), "Courier New")
            fonts.set(qn("w:hAnsi"), "Courier New")
            run_properties.append(fonts)


def _append_inline(paragraph, token, bold: bool = False) -> None:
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
        elif child.type == "softbreak":
            paragraph.add_run(" ")
        elif child.type == "hardbreak":
            paragraph.add_run().add_break()
        elif child.type in {"html_inline", "image"} and child.content:
            _formatting_run(paragraph, child.content, set(marks[-1]))


def _list_style(list_types: list[str]) -> str:
    kind = "Number" if list_types[-1] == "ordered_list_open" else "Bullet"
    level = min(len(list_types), 3)
    suffix = f" {level}" if level > 1 else ""
    return f"List {kind}{suffix}"


def _add_code(document, content: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.left_indent = Inches(0.25)
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.paragraph_format.space_after = Pt(8)
    run = paragraph.add_run(content.rstrip("\n"))
    run.font.name = "Courier New"
    run.font.size = Pt(9)


def _add_table(document, tokens: list, start: int) -> int:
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
            for column_index, (cell_token, is_header) in enumerate(row_cells):
                cell = table.cell(row_index, column_index)
                if cell_token is not None:
                    _append_inline(cell.paragraphs[0], cell_token, bold=is_header)
    return index


def export_docx(source: Path, output: Path, title: str | None = None) -> Path:
    """Convert one UTF-8 Markdown file to an editable DOCX document."""
    if not source.is_file():
        raise ValueError(f"Markdown 文件不存在：{source}")
    if title is not None and not title.strip():
        raise ValueError("--title 不能为空")

    markdown = source.read_text(encoding="utf-8")
    tokens = MarkdownIt("default", {"html": False, "linkify": False}).parse(markdown)
    document = Document()
    list_types: list[str] = []
    quote_depth = 0
    pending_style: str | None = None
    first_heading: str | None = None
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
            _append_inline(paragraph, token)
            if pending_style == "Heading 1" and first_heading is None:
                first_heading = "".join(child.content for child in token.children or [] if child.type in {"text", "code_inline"})
            pending_style = None
        elif token.type in {"fence", "code_block"}:
            _add_code(document, token.content)
        elif token.type == "bullet_list_open" or token.type == "ordered_list_open":
            list_types.append(token.type)
        elif token.type in {"bullet_list_close", "ordered_list_close"}:
            if list_types:
                list_types.pop()
        elif token.type == "blockquote_open":
            quote_depth += 1
        elif token.type == "blockquote_close":
            quote_depth = max(0, quote_depth - 1)
        elif token.type == "table_open":
            index = _add_table(document, tokens, index)
        elif token.type == "hr":
            document.add_paragraph("―")
        index += 1

    document.core_properties.title = (title.strip() if title else None) or first_heading or source.stem
    output.parent.mkdir(parents=True, exist_ok=True)
    document.save(output)
    return output
