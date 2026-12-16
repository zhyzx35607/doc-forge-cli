#!/usr/bin/env python3
"""通过真实 CLI 导出 DOCX，并检查标题、列表和外部链接。"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn


ROOT = Path(__file__).resolve().parents[1]
LINK_TARGET = "https://example.org/docx-smoke"


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="doc-forge-docx-smoke-") as temporary:
        scratch = Path(temporary)
        source = scratch / "smoke.md"
        output = scratch / "smoke.docx"
        source.write_text(
            "# DOCX 正文标题\n\n"
            "## 章节标题\n\n"
            "这是可继续编辑的普通段落。\n\n"
            "- 无序列表内容\n"
            "\n"
            "1. 有序列表内容\n"
            "\n"
            f"[外部链接文本]({LINK_TARGET})\n",
            encoding="utf-8",
        )
        command = [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "docx",
            str(source),
            "--output",
            str(output),
            "--title",
            "DOCX 冒烟标题",
        ]
        result = subprocess.run(
            command,
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        if result.returncode:
            raise RuntimeError(
                f"DOCX CLI 失败，退出码 {result.returncode}:\n"
                f"{result.stdout}{result.stderr}"
            )
        if not output.is_file():
            raise RuntimeError("DOCX CLI 没有生成输出文件")

        document = Document(output)
        paragraphs = {paragraph.text: paragraph for paragraph in document.paragraphs}
        if document.core_properties.title != "DOCX 冒烟标题":
            raise AssertionError("DOCX 文档属性标题不匹配")
        if paragraphs["DOCX 正文标题"].style.name != "Heading 1":
            raise AssertionError("DOCX 一级标题内容或样式不匹配")
        if paragraphs["章节标题"].style.name != "Heading 2":
            raise AssertionError("DOCX 二级标题内容或样式不匹配")
        if "这是可继续编辑的普通段落。" not in paragraphs:
            raise AssertionError("DOCX 普通段落内容缺失")
        for text, style in (
            ("无序列表内容", "List Bullet"),
            ("有序列表内容", "List Number"),
        ):
            paragraph = paragraphs[text]
            if paragraph.style.name != style:
                raise AssertionError(f"DOCX 列表样式不匹配：{text}")
            if paragraph._p.pPr is None or paragraph._p.pPr.numPr is None:
                raise AssertionError(f"DOCX 列表缺少编号属性：{text}")

        external_links = {
            relation.rId: relation.target_ref
            for relation in document.part.rels.values()
            if relation.reltype.endswith("/hyperlink") and relation.is_external
        }
        found_link = any(
            "".join(node.text or "" for node in hyperlink.iter(qn("w:t")))
            == "外部链接文本"
            and external_links.get(hyperlink.get(qn("r:id"))) == LINK_TARGET
            for paragraph in document.paragraphs
            for hyperlink in paragraph._p.iter(qn("w:hyperlink"))
        )
        if not found_link:
            raise AssertionError("DOCX 外部链接文本或目标不匹配")

        print("PASS DOCX CLI 导出标题、列表和外部链接")


if __name__ == "__main__":
    main()
