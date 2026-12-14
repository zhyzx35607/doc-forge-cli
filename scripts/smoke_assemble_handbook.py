#!/usr/bin/env python3
"""通过真实 CLI 验证手册汇编，所有临时文件均放在 TMPDIR 中。"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit
from html.parser import HTMLParser


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "assemble-handbook"
SOURCE_NAMES = ("01-接班准备.md", "02-交班恢复.md")
CHAPTER_TITLES = ("第一章：接班准备", "第二章：交班与恢复")
BACKTICK_SAMPLE = """```markdown
## 检查清单
[围栏链接](02-交班恢复.md#检查清单)
![围栏图片](服务台示意图.svg)
[围栏附件](轮值联络表.txt)
[围栏引用][交班检查引用目标]
[围栏定义]: 不存在的围栏附件.txt
```
"""
TILDE_SAMPLE = """~~~~markdown
# 第二章：交班与恢复
[另一围栏链接](不存在的围栏文档.md#不存在的标题)
~~~~
"""
INLINE_SAMPLE = "`[行内代码链接](不存在的行内文档.md#检查清单)`"
FIRST_EXTRA = f"""
补充内联链接：[交班章节](02-交班恢复.md)。
同页链接：[接班检查](#检查清单)。
引用式章节链接：[交班检查引用][交班检查引用目标]。
再次使用同一引用：[再次引用交班检查][交班检查引用目标]。
同名引用定义：[同名接班引用][值班检查引用]。
引用式资源：![服务台引用][服务台图片引用目标]与[联络附件引用][联络附件引用目标]。
行内代码必须原样保留：{INLINE_SAMPLE}。

{BACKTICK_SAMPLE}
{TILDE_SAMPLE}
[交班检查引用目标]: 02-交班恢复.md#检查清单 "交班检查标题"
[值班检查引用]: 01-接班准备.md#检查清单 "同名接班标题"
[服务台图片引用目标]: <服务台示意图.svg> "图片说明标题"
[联络附件引用目标]: 轮值联络表.txt "附件说明标题"

正文标记：接班章节结束。
"""
SECOND_EXTRA = """
补充内联链接：[接班章节](01-接班准备.md)。
同页链接：[交班检查](#检查清单)。
引用式章节链接：[接班检查引用][接班检查引用目标]。
同名引用定义：[同名交班引用][值班检查引用]。

[接班检查引用目标]: 01-接班准备.md#检查清单 "接班检查标题"
[值班检查引用]: 02-交班恢复.md#检查清单 "同名交班标题"

正文标记：交班章节结束。
"""
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
TOC_RE = re.compile(r"^- \[([^\]\n]+)\]\((#[^)\n]+)\)$", re.MULTILINE)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def snapshot(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file()
    }


def run_command(
    command: list[str], work: Path, env: dict[str, str], *, quiet: bool = False
) -> str:
    if not quiet:
        print(f"执行命令：{' '.join(command)}", flush=True)
    try:
        result = subprocess.run(
            command,
            cwd=work,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError as error:
        raise RuntimeError(
            "未找到所需命令；请先安装 doc-forge，或添加 --clean-install。"
        ) from error
    output = result.stdout + result.stderr
    require(
        result.returncode == 0,
        f"命令退出码应为 0，实际为 {result.returncode}：{' '.join(command)}\n{output}",
    )
    if not quiet and output:
        print(output, end="" if output.endswith("\n") else "\n")
    return result.stdout


def cli_environment(work: Path, clean_install: bool) -> dict[str, str]:
    environment = os.environ.copy()
    temporary = work / "临时文件"
    temporary.mkdir()
    environment.update(
        {
            "TMPDIR": str(temporary),
            "TEMP": str(temporary),
            "TMP": str(temporary),
            "PIP_CACHE_DIR": str(work / "缓存" / "pip"),
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PIP_NO_INPUT": "1",
            "UV_CACHE_DIR": str(work / "缓存" / "uv"),
            "XDG_CACHE_HOME": str(work / "缓存"),
            "PYTHONPYCACHEPREFIX": str(work / "缓存" / "python"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUTF8": "1",
        }
    )
    for variable in ("PYTHONPATH", "PYTHONHOME"):
        environment.pop(variable, None)

    if clean_install:
        print("正在临时目录中创建独立虚拟环境并安装当前仓库。", flush=True)
        virtualenv = work / "venv"
        environment.pop("VIRTUAL_ENV", None)
        run_command(
            [sys.executable, "-m", "venv", str(virtualenv)],
            work,
            environment,
            quiet=True,
        )
        installation_source = work / "安装源码"
        installation_source.mkdir()
        for filename in ("pyproject.toml", "README.md", "LICENSE"):
            shutil.copy2(ROOT / filename, installation_source / filename)
        shutil.copytree(
            ROOT / "doc_forge",
            installation_source / "doc_forge",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        binary_directory = virtualenv / ("Scripts" if os.name == "nt" else "bin")
        python = binary_directory / ("python.exe" if os.name == "nt" else "python")
        run_command(
            [str(python), "-m", "pip", "install", str(installation_source)],
            work,
            environment,
            quiet=True,
        )
        environment["PATH"] = os.pathsep.join(
            (str(binary_directory), environment.get("PATH", ""))
        )
        environment["VIRTUAL_ENV"] = str(virtualenv)

    executable = shutil.which("doc-forge", path=environment.get("PATH"))
    require(
        executable is not None,
        "PATH 中未找到 doc-forge；请先安装项目，或添加 --clean-install。",
    )
    if clean_install:
        require(
            Path(executable).parent == binary_directory,
            "PATH 未指向本次干净安装产生的 doc-forge。",
        )
    print(f"使用已安装的 CLI：{executable}", flush=True)
    return environment


def outside_fences(text: str) -> str:
    visible: list[str] = []
    fence_marker = ""
    for line in text.splitlines():
        match = FENCE_RE.match(line)
        if not fence_marker:
            if match:
                fence_marker = match.group(1)
            else:
                visible.append(line)
        elif (
            match
            and match.group(1)[0] == fence_marker[0]
            and len(match.group(1)) >= len(fence_marker)
            and not match.group(2).strip()
        ):
            fence_marker = ""
    require(not fence_marker, "输出的代码围栏没有闭合。")
    return "\n".join(visible)


class RenderedHeadingParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.targets: dict[str, tuple[str, str]] = {}
        self.chapter = ""
        self.current: tuple[str, str] | None = None
        self.parts: list[str] = []
        self.skip_anchor = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"} and attributes.get("id"):
            require(self.current is None, "渲染 HTML 中标题标签不匹配。")
            self.current = (tag, str(attributes["id"]))
            self.parts = []
        elif self.current and tag == "a":
            self.skip_anchor = "heading-anchor" in (attributes.get("class") or "").split()

    def handle_endtag(self, tag: str) -> None:
        if self.current and tag == "a" and self.skip_anchor:
            self.skip_anchor = False
        if self.current and tag == self.current[0]:
            title = "".join(self.parts).strip()
            if tag == "h1" and title in CHAPTER_TITLES:
                self.chapter = title
            self.targets[self.current[1]] = (title, self.chapter)
            self.current = None
            self.parts = []

    def handle_data(self, data: str) -> None:
        if self.current and not self.skip_anchor:
            self.parts.append(data)


def rendered_heading_targets(
    output: Path, work: Path, environment: dict[str, str]
) -> dict[str, tuple[str, str]]:
    source = work / f"锚点渲染-{output.stem}"
    source.mkdir()
    staged_markdown = source / "assembled.md"
    shutil.copy2(output, staged_markdown)
    rendered = work / f"实际渲染-{output.stem}"
    run_command(
        ["doc-forge", "build", str(source), "--out", str(rendered)],
        work,
        environment,
        quiet=True,
    )
    html = rendered / "assembled.html"
    require(html.is_file(), f"doc-forge build 未生成实际 HTML：{html}")
    parser = RenderedHeadingParser()
    parser.feed(html.read_text(encoding="utf-8"))
    parser.close()
    require(bool(parser.targets), "实际渲染的 HTML 中没有带 ID 的标题。")
    return parser.targets


def inline_url(text: str, label: str, *, image: bool = False) -> str:
    prefix = "!" if image else r"(?<!!)"
    matches = re.findall(rf"{prefix}\[{re.escape(label)}\]\(([^)\n]+)\)", text)
    require(len(matches) == 1, f"输出中应恰好保留一个链接：{label}")
    return matches[0]


def reference_url(text: str, label: str) -> str:
    matches = re.findall(
        rf"^\[{re.escape(label)}\]:[ \t]*(?:<([^>\n]+)>|(\S+))", text, re.MULTILINE
    )
    require(len(matches) == 1, f"输出中应恰好保留一个引用定义：{label}")
    return matches[0][0] or matches[0][1]


def used_reference_url(text: str, label: str) -> str:
    matches = re.findall(rf"\[{re.escape(label)}\]\[([^\]\n]+)\]", text)
    require(len(matches) == 1, f"输出中应恰好保留一个引用式链接：{label}")
    return reference_url(text, matches[0])


def check_anchor(
    url: str, targets: dict[str, tuple[str, str]], title: str, chapter: str
) -> None:
    parsed = urlsplit(url)
    require(
        not parsed.scheme and not parsed.netloc and not parsed.path and bool(parsed.fragment),
        f"章节链接未改为文内锚点：{url}",
    )
    require(
        targets.get(unquote(parsed.fragment)) == (title, chapter),
        f"锚点未指向预期章节中的标题：{url}，预期 {chapter} / {title}",
    )


def check_resource(url: str, output: Path, expected: Path) -> None:
    parsed = urlsplit(url)
    relative = Path(unquote(parsed.path))
    require(
        not parsed.scheme and not parsed.netloc and not relative.is_absolute(),
        f"本地资源未保留为相对路径：{url}",
    )
    resolved = (output.parent / relative).resolve()
    require(resolved == expected.resolve(), f"输出资源路径解析错误：{url}")
    require(resolved.is_file(), f"输出引用的资源不存在：{resolved}")
    require(resolved.read_bytes() == expected.read_bytes(), f"资源内容发生改变：{resolved}")


def check_output(
    output: Path,
    expected_order: tuple[str, ...],
    sources: Path,
    targets: dict[str, tuple[str, str]],
) -> None:
    content = output.read_bytes()
    text = content.decode("utf-8")
    for sample in (BACKTICK_SAMPLE, TILDE_SAMPLE, INLINE_SAMPLE):
        require(content.count(sample.encode("utf-8")) == 1, "代码围栏或行内代码未原样保留。")
    visible = outside_fences(text)
    first_chapter = min(visible.index(f"# {title}\n") for title in CHAPTER_TITLES)
    toc = TOC_RE.findall(visible[:first_chapter])
    require(tuple(title for title, _ in toc) == expected_order, "目录没有保留输入顺序。")
    require(
        tuple(chapter for title, chapter in targets.values() if title in CHAPTER_TITLES)
        == expected_order,
        "章节正文没有保留输入顺序，或错误地收录了代码围栏中的伪标题。",
    )
    for title, url in toc:
        check_anchor(url, targets, title, title)

    first_title, second_title = CHAPTER_TITLES
    for label, title, chapter in (
        ("交班与恢复", "检查清单", second_title),
        ("接班准备", "检查清单", first_title),
        ("交班章节", second_title, second_title),
        ("接班章节", first_title, first_title),
        ("接班检查", "检查清单", first_title),
        ("交班检查", "检查清单", second_title),
    ):
        check_anchor(inline_url(visible, label), targets, title, chapter)
    for label, chapter in (
        ("交班检查引用目标", second_title),
        ("接班检查引用目标", first_title),
    ):
        check_anchor(reference_url(visible, label), targets, "检查清单", chapter)
    for label, chapter in (
        ("同名接班引用", first_title),
        ("同名交班引用", second_title),
    ):
        check_anchor(used_reference_url(visible, label), targets, "检查清单", chapter)
    require(
        len([target for target in targets.values() if target[0] == "检查清单"]) == 2,
        "两个章节的同名标题没有分别生成独立锚点。",
    )

    for usage in (
        "[交班检查引用][交班检查引用目标]",
        "[再次引用交班检查][交班检查引用目标]",
        "[接班检查引用][接班检查引用目标]",
        "![服务台引用][服务台图片引用目标]",
        "[联络附件引用][联络附件引用目标]",
    ):
        require(usage in visible, f"引用式链接的正文被改动：{usage}")
    for title in (
        "交班检查标题", "接班检查标题", "同名接班标题", "同名交班标题", "图片说明标题", "附件说明标题"
    ):
        require(f'"{title}"' in visible, f"引用定义的标题丢失：{title}")

    image = sources / "服务台示意图.svg"
    attachment = sources / "轮值联络表.txt"
    check_resource(inline_url(visible, "服务台与交接资料摆放示意", image=True), output, image)
    check_resource(inline_url(visible, "轮值联络表"), output, attachment)
    check_resource(reference_url(visible, "服务台图片引用目标"), output, image)
    check_resource(reference_url(visible, "联络附件引用目标"), output, attachment)
    require("正文标记：接班章节结束。" in text, "接班章节的正文丢失。")
    require("正文标记：交班章节结束。" in text, "交班章节的正文丢失。")


def smoke(work: Path, environment: dict[str, str]) -> None:
    original_hashes = snapshot(EXAMPLE)
    require(bool(original_hashes), "仓库中的手册汇编示例不存在或为空。")
    fixture = shutil.copytree(EXAMPLE, work / "示例副本")
    sources = fixture / "文档"
    paths = tuple(sources / name for name in SOURCE_NAMES)
    for path, extra in zip(paths, (FIRST_EXTRA, SECOND_EXTRA), strict=True):
        path.write_text(path.read_text(encoding="utf-8").rstrip() + "\n" + extra, encoding="utf-8")
    source_hashes = snapshot(fixture)
    scenarios = (
        (paths, CHAPTER_TITLES, work / "发布" / "审阅" / "深层" / "正序手册.md"),
        (paths[::-1], CHAPTER_TITLES[::-1], work / "发布" / "归档" / "再深" / "手册" / "反序手册.md"),
    )
    try:
        for ordered_paths, titles, output in scenarios:
            require(
                len(output.parent.relative_to(work).parts)
                > len(sources.relative_to(work).parts),
                "烟雾验证的输出目录必须比输入目录更深。",
            )
            run_command(
                ["doc-forge", "assemble", *(str(path) for path in ordered_paths), "--out", str(output), "--yes"],
                work,
                environment,
            )
            require(output.is_file(), f"汇编没有生成 Markdown 文件：{output}")
            targets = rendered_heading_targets(output, work, environment)
            check_output(output, titles, sources, targets)
            audit = run_command(
                ["doc-forge", "link-audit", str(output), "--skip-web", "--format", "json"],
                work,
                environment,
                quiet=True,
            )
            records = json.loads(audit)
            require(bool(records), "离线链接审计未检查任何链接。")
            require(all(record["reason"] is None for record in records), "汇编结果存在断链。")
            print(f"验证通过：{output.name}，目录锚点、资源和 {len(records)} 个链接均有效。")
    finally:
        require(snapshot(fixture) == source_hashes, "汇编改动了临时副本中的源文件或附件。")
        require(snapshot(EXAMPLE) == original_hashes, "烟雾验证改动了仓库中的示例源文件。")
    print("手册汇编验证通过：正序与反序、不同输出深度、代码原样保留和全部源文件哈希均通过。")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--clean-install",
        action="store_true",
        help="在 TMPDIR 下新建独立虚拟环境并安装当前仓库，通过安装后的 PATH 调用 CLI",
    )
    arguments = parser.parse_args()
    try:
        temporary_root = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).expanduser().resolve()
        temporary_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="doc-forge-assemble-", dir=temporary_root) as temporary:
            work = Path(temporary)
            smoke(work, cli_environment(work, arguments.clean_install))
    except (OSError, RuntimeError, UnicodeError, ValueError) as error:
        parser.exit(1, f"手册汇编烟雾验证失败：{error}\n")


if __name__ == "__main__":
    main()
