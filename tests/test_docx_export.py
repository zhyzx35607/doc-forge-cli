from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree


def test_docx_cli_exports_editable_markdown_formatting(tmp_path: Path) -> None:
    source = tmp_path / "输入.md"
    source.write_text(
        "# 导出标题\n\n## 二级标题\n\n"
        "- 无序项目\n- **加粗文本**\n\n"
        "1. 有序项目\n\n[外部链接](https://example.org/guide)\n\n"
        "```python\nprint('可编辑代码')\n```\n",
        encoding="utf-8",
    )
    output = tmp_path / "结果" / "导出.docx"

    result = subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "docx", str(source), "-o", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert output.is_file()
    with zipfile.ZipFile(output) as archive:
        document = ElementTree.fromstring(archive.read("word/document.xml"))
        relationships = ElementTree.fromstring(archive.read("word/_rels/document.xml.rels"))

    word = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs = document.findall(f".//{word}p")
    text = "".join(node.text or "" for node in document.findall(f".//{word}t"))
    styles = [
        paragraph.find(f"{word}pPr/{word}pStyle").get(f"{word}val")
        for paragraph in paragraphs
        if paragraph.find(f"{word}pPr/{word}pStyle") is not None
    ]

    assert all(value in text for value in ("导出标题", "二级标题", "无序项目", "有序项目", "可编辑代码"))
    assert "Heading1" in styles and "Heading2" in styles
    assert "ListBullet" in styles and "ListNumber" in styles
    assert any(
        relation.get("Target") == "https://example.org/guide"
        and relation.get("TargetMode") == "External"
        for relation in relationships
    )
