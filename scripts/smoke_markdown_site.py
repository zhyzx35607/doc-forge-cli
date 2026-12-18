#!/usr/bin/env python3
"""通过真实 CLI 验证 Markdown 目录的离线站点导出。"""

from __future__ import annotations

import html
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run_cli(source: Path, output: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "site-export",
            str(source),
            "--out",
            str(output),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="doc-forge-markdown-site-") as temporary:
        work = Path(temporary)
        source = work / "中文 手册"
        output = work / "站点 输出"
        documents = {
            "index.md": (
                "# 手册首页\n\n首页正文已导出。\n\n"
                "[开始阅读](指南/01-开始%20阅读.md#准备步骤)\n\n"
                "![流程图](assets/流程%20图.svg)\n"
            ),
            "指南/01-开始 阅读.md": (
                "# 开始阅读\n\n开始页正文已导出。\n\n"
                "## 准备步骤\n\n准备本地文档与资源。\n\n"
                "[备份说明](维护/02-备份.markdown#恢复步骤)\n\n"
                '```python\nprint("离线站点")\n```\n'
            ),
            "指南/维护/02-备份.markdown": (
                "# 备份说明\n\n备份页正文已导出。\n\n"
                "## 恢复步骤\n\n按照文档恢复数据。\n\n"
                "[返回首页正文](../../index.md#手册首页)\n\n"
                "![流程图](../../assets/流程%20图.svg)\n"
            ),
        }
        for relative, content in documents.items():
            path = source / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        resource = source / "assets" / "流程 图.svg"
        resource.parent.mkdir()
        resource.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="40">'
            '<rect width="120" height="40" fill="#315b83"/>'
            '<title>本地流程图</title></svg>\n',
            encoding="utf-8",
        )

        source_entries = sorted(path.relative_to(source).as_posix() for path in source.rglob("*"))
        source_bytes = {
            path.relative_to(source).as_posix(): path.read_bytes()
            for path in source.rglob("*") if path.is_file()
        }

        result = run_cli(source, output)
        require(
            result.returncode == 0,
            f"site-export 导出失败，退出码 {result.returncode}\n{result.stdout}{result.stderr}",
        )
        require("已生成离线文档站" in result.stdout, "成功输出缺少中文导出提示")
        print(result.stdout, end="")

        pages = [output / Path(relative).with_suffix(".html") for relative in documents]
        titles = ["手册首页", "开始阅读", "备份说明"]
        markers = ["首页正文已导出。", "开始页正文已导出。", "备份页正文已导出。"]
        page_html: dict[Path, str] = {}
        for page, title, marker in zip(pages, titles, markers):
            require(page.is_file(), f"缺少导出的页面 {page.relative_to(output)}")
            markup = page.read_text(encoding="utf-8")
            page_html[page] = markup
            main_match = re.search(r'<main\b[^>]*>(.*?)</main>', markup, re.S)
            require(main_match is not None, f"页面缺少正文区域 {page.name}")
            body = main_match.group(1)
            require(marker in body, f"页面正文没有导出 {page.name}")
            require(
                re.search(
                    rf'<h1\b[^>]*>{re.escape(title)}(?:<a\b[^>]*>.*?</a>)?</h1>',
                    body,
                    re.S,
                ) is not None,
                f"页面缺少标题 {title}",
            )
        code = re.search(r'<pre\b.*?</pre>', page_html[pages[1]], re.S)
        require(code is not None, "开始阅读页缺少代码块")
        require(
            'print("离线站点")' in html.unescape(re.sub(r'<[^>]+>', '', code.group(0))),
            "代码块内容没有完整保留",
        )
        print("通过 首页、嵌套页面正文、中文标题与代码块")

        for index, page in enumerate(pages):
            markup = page_html[page]
            navigation_match = re.search(r'<nav aria-label="文档目录">(.*?)</nav>', markup, re.S)
            require(navigation_match is not None, f"页面缺少文档目录 {page.name}")
            navigation = navigation_match.group(1)
            navigation_links = re.findall(r'<a\b([^>]*)>(.*?)</a>', navigation, re.S)
            for target, title in zip(pages, titles):
                matches = [(attrs, label) for attrs, label in navigation_links if label == title]
                require(len(matches) == 1, f"目录没有唯一列出 {title}")
                attributes = dict(re.findall(r'([\w-]+)="([^"]*)"', matches[0][0]))
                href = unquote(urlsplit(html.unescape(attributes["href"])).path)
                require((page.parent / href).resolve() == target.resolve(), f"目录链接目标错误 {title}")
                require(
                    (attributes.get("aria-current") == "page") == (target == page),
                    f"目录当前页标记错误 {title}",
                )
            folder_depths = []
            for folder in ("指南", "维护"):
                marker = f'<li class="folder"><span>{folder}</span><ul>'
                require(marker in navigation, f"目录缺少文件夹层级 {folder}")
                before_folder = navigation[:navigation.index(marker)]
                folder_depths.append(before_folder.count("<ul>") - before_folder.count("</ul>"))
            require(folder_depths[1] > folder_depths[0], "维护目录没有嵌套在指南目录中")

            for relation, offset in (("prev", -1), ("next", 1)):
                matches = re.findall(rf'<a\b[^>]*rel="{relation}"[^>]*href="([^"]+)"', markup)
                target_index = index + offset
                if 0 <= target_index < len(pages):
                    require(len(matches) == 1, f"页面缺少唯一的 {relation} 导航 {page.name}")
                    target = (page.parent / unquote(urlsplit(html.unescape(matches[0])).path)).resolve()
                    require(target == pages[target_index].resolve(), f"上一篇或下一篇目标错误 {page.name}")
                else:
                    require(not matches, f"边界页面出现多余的 {relation} 导航 {page.name}")
            home_links = re.findall(r'<a\b[^>]*href="([^"]+)"[^>]*>首页</a>', markup)
            require(bool(home_links), f"页面缺少首页导航 {page.name}")
            for href in home_links:
                target = (page.parent / unquote(urlsplit(html.unescape(href)).path)).resolve()
                require(target == pages[0].resolve(), f"首页导航目标错误 {page.name}")
        print("通过 两层目录、当前页标记、上一篇、下一篇与首页导航")

        expected_links = [
            (pages[0], pages[1], "准备步骤"),
            (pages[1], pages[2], "恢复步骤"),
            (pages[2], pages[0], "手册首页"),
        ]
        for page, expected_target, expected_fragment in expected_links:
            found = False
            for href in re.findall(r'<a\b[^>]*href="([^"]+)"', page_html[page]):
                parsed = urlsplit(html.unescape(href))
                target = (page.parent / unquote(parsed.path)).resolve()
                if target == expected_target.resolve() and unquote(parsed.fragment) == expected_fragment:
                    found = True
            require(found, f"跨文档链接或中文锚点错误 {page.name} → {expected_fragment}")

        reference_count = 0
        for page, markup in page_html.items():
            for reference in re.findall(r'\b(?:href|src)="([^"]+)"', markup):
                parsed = urlsplit(html.unescape(reference))
                require(
                    not parsed.scheme and not parsed.netloc and not parsed.path.startswith("/"),
                    f"离线引用没有使用相对地址 {reference}",
                )
                target = (page.parent / unquote(parsed.path)).resolve() if parsed.path else page.resolve()
                require(target.is_relative_to(output.resolve()), f"引用超出导出目录 {reference}")
                require(target.is_file(), f"本地引用目标不存在 {page.name} → {reference}")
                if parsed.fragment:
                    fragment = html.escape(unquote(parsed.fragment), quote=True)
                    require(
                        f'id="{fragment}"' in target.read_text(encoding="utf-8"),
                        f"中文锚点目标不存在 {reference}",
                    )
                reference_count += 1
        for page in (pages[0], pages[2]):
            images = re.findall(r'<img\b[^>]*src="([^"]+)"', page_html[page])
            require(len(images) == 1, f"页面缺少本地图片 {page.name}")
            target = (page.parent / unquote(urlsplit(html.unescape(images[0])).path)).resolve()
            require(target == (output / "assets" / "流程 图.svg").resolve(), "本地图片路径错误")
            require(target.read_bytes() == resource.read_bytes(), "本地资源字节发生变化")
        require("%20" in page_html[pages[0]], "链接中的空格没有进行 URL 编码")
        print(f"通过 跨文档相对链接、中文锚点与本地资源，共检查 {reference_count} 个引用")

        missing = work / "不存在的中文 目录"
        failure = run_cli(missing, work / "错误路径输出")
        diagnostic = failure.stdout + failure.stderr
        require(failure.returncode != 0, "不存在的输入目录没有返回非零退出码")
        require(
            "错误" in diagnostic and "目录不存在" in diagnostic and str(missing) in diagnostic,
            f"中文路径错误缺少中文诊断\n{diagnostic}",
        )
        print(f"通过 中文错误路径与诊断，退出码 {failure.returncode}")

        current_entries = sorted(path.relative_to(source).as_posix() for path in source.rglob("*"))
        current_bytes = {
            path.relative_to(source).as_posix(): path.read_bytes()
            for path in source.rglob("*") if path.is_file()
        }
        require(current_entries == source_entries, "源目录中的文件或目录列表发生变化")
        require(current_bytes == source_bytes, "源文件字节发生变化")
        print(f"通过 源目录列表与全部 {len(source_bytes)} 个文件字节保持不变")

    print("Markdown 离线站点端到端烟测通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
