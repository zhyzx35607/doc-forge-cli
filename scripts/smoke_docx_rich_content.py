#!/usr/bin/env python3
"""通过已安装的真实 CLI 验证可编辑表格、本地图片和既有正文格式。"""

from __future__ import annotations

import base64
import shutil
import socket
import subprocess
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import quote, unquote
from xml.etree import ElementTree

from docx import Document
from docx.oxml.ns import qn


LINK_TARGET = "https://example.org/docx-rich-smoke"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
)


def main() -> None:
    executable = shutil.which("doc-forge")
    if executable is None:
        raise RuntimeError("PATH 中找不到 doc-forge，请先安装项目并激活对应环境")

    with tempfile.TemporaryDirectory(prefix="doc-forge-docx-rich-") as temporary:
        scratch = Path(temporary)
        source_dir = scratch / "中文文档"
        image = source_dir / "图片" / "本地图.png"
        image.parent.mkdir(parents=True)
        image.write_bytes(PNG)
        source = source_dir / "富内容.md"
        source.write_text(
            "# 中文正文标题\n\n## 表格与图片\n\n"
            "这是可继续编辑的普通段落。\n\n"
            "- 无序列表内容\n\n1. 有序列表内容\n\n"
            f"[外部链接文本]({LINK_TARGET})\n\n"
            "| 项目 | 状态 | 操作说明 |\n"
            "| --- | --- | --- |\n"
            "| 文档 | 中文单元格 | **加粗内容**与普通文本 |\n"
            "| 图像 | 本地嵌入 | *斜体内容*与`代码` |\n\n"
            f"[![中文本地图](图片/本地图.png)]({LINK_TARGET})\n",
            encoding="utf-8",
        )
        elsewhere = scratch / "不同工作目录"
        elsewhere.mkdir()
        for cwd, name in ((source_dir, "首次导出"), (elsewhere, "切换目录")):
            output = scratch / "交付" / f"{name}.docx"
            result = subprocess.run(
                [executable, "docx", str(source), "--output", str(output),
                 "--title", "中文富内容冒烟"],
                cwd=cwd,
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
                timeout=30,
            )
            if result.returncode or not output.is_file():
                raise RuntimeError(f"{name}失败：\n{result.stdout}{result.stderr}")

            document = Document(output)
            paragraphs = {paragraph.text: paragraph for paragraph in document.paragraphs}
            assert document.core_properties.title == "中文富内容冒烟", "文档属性标题不匹配"
            assert paragraphs["中文正文标题"].style.name == "Heading 1", "一级标题样式丢失"
            assert paragraphs["表格与图片"].style.name == "Heading 2", "二级标题样式丢失"
            assert "这是可继续编辑的普通段落。" in paragraphs, "普通段落丢失"
            for text, style in (("无序列表内容", "List Bullet"), ("有序列表内容", "List Number")):
                paragraph = paragraphs[text]
                assert paragraph.style.name == style, f"列表样式丢失：{text}"
                assert paragraph._p.pPr.numPr is not None, f"列表编号属性丢失：{text}"

            assert len(document.tables) == 1, "没有生成唯一的可编辑表格"
            table = document.tables[0]
            assert [[cell.text for cell in row.cells] for row in table.rows] == [
                ["项目", "状态", "操作说明"],
                ["文档", "中文单元格", "加粗内容与普通文本"],
                ["图像", "本地嵌入", "斜体内容与代码"],
            ], "表头、中文单元格或基础文本不匹配"
            assert any(run.bold for run in table.cell(1, 2).paragraphs[0].runs), "单元格加粗格式丢失"
            assert any(run.italic for run in table.cell(2, 2).paragraphs[0].runs), "单元格斜体格式丢失"
            assert len(document.inline_shapes) == 1, "没有生成唯一的内嵌图片"

            with zipfile.ZipFile(output) as archive:
                xml = ElementTree.fromstring(archive.read("word/document.xml"))
                relationships = ElementTree.fromstring(archive.read("word/_rels/document.xml.rels"))
                assert len(xml.findall(f".//{qn('w:tbl')}")) == 1, "表格不是原生 Word 表格"
                assert xml.find(f".//{qn('w:trPr')}/{qn('w:tblHeader')}") is not None, "表头标记丢失"
                image_relations = [
                    relation for relation in relationships
                    if relation.get("Type", "").endswith("/image")
                ]
                assert len(image_relations) == 1, "图片关系数量不匹配"
                relation = image_relations[0]
                target = relation.get("Target", "")
                assert relation.get("TargetMode") != "External", "图片仍依赖外部文件"
                assert target.startswith("media/"), "图片没有保存在 DOCX 包内"
                assert archive.read(f"word/{target}") == PNG, "包内图片与本地图字节不符"
                blips = xml.findall(f".//{qn('a:blip')}")
                assert len(blips) == 1, "图片绘图引用数量不匹配"
                assert blips[0].get(qn("r:embed")) == relation.get("Id"), "图片缺少嵌入关系"
                assert blips[0].get(qn("r:link")) is None, "图片包含外部文件引用"
                links = [
                    relation for relation in relationships
                    if relation.get("Type", "").endswith("/hyperlink")
                    and relation.get("Target") == LINK_TARGET
                    and relation.get("TargetMode") == "External"
                ]
                assert len(links) == 1, "外部超链接关系丢失"
                assert any(
                    hyperlink.get(qn("r:id")) == links[0].get("Id")
                    and "".join(node.text or "" for node in hyperlink.iter(qn("w:t"))) == "外部链接文本"
                    for hyperlink in xml.iter(qn("w:hyperlink"))
                ), "超链接正文或目标不匹配"
                image_link = xml.find(f".//{qn('wp:docPr')}/{qn('a:hlinkClick')}")
                assert image_link is not None, "图片的超链接丢失"
                assert image_link.get(qn("r:id")) == links[0].get("Id"), "图片的超链接目标不匹配"

            table.cell(1, 1).text = "已编辑的中文内容"
            edited = output.with_name(f"{name}-编辑后.docx")
            document.save(edited)
            reopened = Document(edited)
            assert reopened.tables[0].cell(1, 1).text == "已编辑的中文内容", "表格不能继续编辑保存"
            assert len(reopened.inline_shapes) == 1, "编辑保存后内嵌图片丢失"
            print(f"通过：{name}，标题、正文、列表、超链接、可编辑中文表格和内嵌 PNG 均正确")

        with socket.create_server(("127.0.0.1", 0)) as network_probe:
            network_probe.setblocking(False)
            remote_image = f"http://127.0.0.1:{network_probe.getsockname()[1]}/offline.png"
            for name, image_source, diagnostic in (
                ("缺失本地图", quote("图片/缺失 图.png"), "图片文件不存在"),
                ("远程图片", remote_image, "仅支持嵌入本地图片"),
            ):
                invalid = source_dir / f"{name}.md"
                invalid.write_text(f"# {name}\n\n![错误图片]({image_source})\n", encoding="utf-8")
                output = scratch / f"{name}.docx"
                result = subprocess.run(
                    [executable, "docx", str(invalid), "--output", str(output)],
                    cwd=elsewhere,
                    text=True,
                    encoding="utf-8",
                    capture_output=True,
                    check=False,
                    timeout=10,
                )
                try:
                    connection, address = network_probe.accept()
                except BlockingIOError:
                    pass
                else:
                    connection.close()
                    raise AssertionError(f"{name}不应联网，实际连接为：{address}")
                report = result.stdout + result.stderr
                expected_path = (
                    str(source_dir / unquote(image_source)) if name == "缺失本地图" else image_source
                )
                assert result.returncode != 0, f"{name}未返回非零退出码"
                assert diagnostic in report, f"{name}缺少中文原因：{report}"
                assert image_source in report and expected_path in report, f"{name}缺少源路径：{report}"
                assert not output.exists(), f"{name}失败后留下了误导性的输出文件"
                assert "Traceback" not in report, f"{name}泄露了异常堆栈"
                print(f"通过：{name}返回中文原因与源路径，未生成输出，也未连接本机网络探针")

        image.unlink()
        assert len(Document(edited).inline_shapes) == 1, "删除源图片后 DOCX 无法独立回读"

    print("DOCX 富内容冒烟验证通过：更换工作目录与离线交付均正常，临时资源已清理。")


if __name__ == "__main__":
    main()
