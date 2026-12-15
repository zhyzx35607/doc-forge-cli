#!/usr/bin/env python3
"""通过真实 CLI 检查 Markdown 离线资源包，全部临时文件位于 TMPDIR。"""

from __future__ import annotations

import base64
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import zipfile
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path, PurePosixPath
from urllib.parse import quote, unquote, urlsplit

from markdown_it import MarkdownIt


ROOT = Path(__file__).resolve().parents[1]
SOURCE_NAMES = ("文档/入门.md", "章节/安装.md", "章节/安装别名.md")
IMAGE_NAMES = (
    "图片/嵌套/架构图.svg",
    "图片/截图 例图.png",
    "图片/HTML示意图.svg",
    "图片/别名.svg",
)
SECRET = b"OFFLINE_BUNDLE_OUTSIDE_SECRET_MUST_NOT_LEAK"
SourceSnapshot = dict[str, tuple[str, bytes | str]]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def snapshot(root: Path) -> SourceSnapshot:
    result: SourceSnapshot = {}
    for path in root.rglob("*"):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[name] = ("符号链接", os.readlink(path))
        elif path.is_file():
            result[name] = ("普通文件", path.read_bytes())
        elif path.is_dir():
            result[name] = ("目录", "")
        else:
            raise RuntimeError(f"源目录包含非预期文件类型：{name}")
    return result


class NetworkObserver(HTTPServer):
    def __init__(self) -> None:
        self.contacts: list[tuple[str, int]] = []
        super().__init__(("127.0.0.1", 0), BaseHTTPRequestHandler)

    def get_request(self) -> tuple[socket.socket, tuple[str, int]]:
        connection, address = super().get_request()
        connection.settimeout(1)
        self.contacts.append(address)
        return connection, address


class ImageReferences(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.targets: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "img":
            self.targets.append(dict(attrs).get("src") or "")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def actual_images(data: bytes) -> list[str]:
    markdown = MarkdownIt("default", {"html": True})
    markdown.validateLink = lambda target: True
    parser = ImageReferences()
    parser.feed(markdown.render(data.decode("utf-8-sig")))
    parser.close()
    return parser.targets


def write_source(root: Path, name: str, content: str | bytes) -> None:
    destination = root / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)


def create_sources(work: Path, network: str) -> tuple[Path, Path, Path]:
    root = work / "文档根目录"
    outside = work / "根外隔离"
    current = work / "根外工作目录"
    for directory in (root, outside, current):
        directory.mkdir()
    write_source(outside, "秘密.svg", SECRET)
    write_source(outside, "秘密文档.md", b"# " + SECRET + b"\n")
    write_source(current, "文档/入门.md", "# 不应读取工作目录同名文档\n\n![缺失](不应读取.png)\n")

    picture = '<svg xmlns="http://www.w3.org/2000/svg"><text>中文架构图</text></svg>\n'
    write_source(root, IMAGE_NAMES[0], picture)
    write_source(
        root,
        IMAGE_NAMES[1],
        base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
        ),
    )
    write_source(root, IMAGE_NAMES[2], picture.replace("架构", "HTML"))
    write_source(root, "图片/未使用.svg", picture.replace("架构", "未使用"))
    (root / IMAGE_NAMES[3]).symlink_to("嵌套/架构图.svg")
    (root / "图片/越界别名.svg").symlink_to(outside / "秘密.svg")

    first = f'''# 中文离线入门

![架构图](../图片/嵌套/架构图.svg "中文标题")
![重复完整引用](../图片/嵌套/架构图.svg)
![编码中文路径]({quote('../图片/嵌套/架构图.svg')}?版本=一#示意)
![引用图片][截图]
[![嵌套图片](../图片/嵌套/架构图.svg)](../章节/安装.md)

行内 HTML：<img src="../图片/HTML示意图.svg?尺寸=一&amp;主题=二" alt="中文示意">。

<div>
<img src="../图片/HTML示意图.svg" alt="块级示意" />
</div>

[所选安装文档](../章节/安装.md)
[不应递归的文档](../未选文档.md)
[不应收集的附件](../附件/说明.txt)
<a href="../附件/说明.txt">HTML 附件链接</a>
[外部页面]({network}/network-page.html)
![网络图片]({network}/network-image.png)
![协议相对图片]({network.removeprefix('http:')}/protocol-image.png)
![其他协议图片]({network.replace('http:', 'ftp:')}/other-image.png)
![内嵌数据图片](data:image/png;base64,AA==)

行内代码：`![不应解析](../图片/行内缺失.png)`。

```markdown
![围栏内缺失图片](../图片/围栏缺失.png)
<img src="../图片/围栏HTML缺失.svg">
```

    ![缩进代码缺失图片](../图片/缩进缺失.png)

[截图]: <../图片/截图 例图.png> "引用标题"
[未使用定义]: ../图片/未使用.svg
[未使用缺失定义]: ../图片/定义缺失.svg
'''
    write_source(root, SOURCE_NAMES[0], b"\xef\xbb\xbf" + first.replace("\n", "\r\n").encode("utf-8"))
    write_source(
        root,
        SOURCE_NAMES[1],
        '# 中文安装\n\n![复用图片](../图片/嵌套/架构图.svg)\n\n'
        '![根内符号链接](../图片/别名.svg)\n\n![再次引用][截图]\n\n'
        '[截图]: <../图片/截图 例图.png> "第二篇标题"\n',
    )
    (root / SOURCE_NAMES[2]).symlink_to("安装.md")
    write_source(root, "未选文档.md", "# 不应递归\n\n![递归会失败](递归缺失.png)\n")
    write_source(root, "附件/说明.txt", "仅为普通附件，不能随正文链接递归收集。\n")

    failures = {
        "缺失": f"![缺失图片](../图片/实际缺失.png)\n\n[外链]({network}/missing-page.html)\n",
        "根外": "![根外图片](../../根外隔离/秘密.svg)\n",
        "绝对路径": f"![绝对本地图片](<{outside / '秘密.svg'}>)\n",
        "文件协议": f"![文件协议图片]({(outside / '秘密.svg').as_uri()})\n",
        "符号链接": "![越界符号链接](../图片/越界别名.svg)\n",
        "响应式图片": '<img src="../图片/嵌套/架构图.svg" srcset="../图片/未使用.svg 2x">\n',
    }
    for name, body in failures.items():
        write_source(root, f"失败/{name}.md", f"# {name}应阻止生成\n\n{body}")
    (root / "失败/根外文档.md").symlink_to(outside / "秘密文档.md")
    return root, outside, current


def run_cli(
    sources: tuple[str, ...],
    *,
    root: Path,
    output: Path,
    current: Path,
    environment: dict[str, str],
    originals: dict[Path, SourceSnapshot],
    observer: NetworkObserver,
    expected: int = 0,
    dry_run: bool = False,
) -> str:
    command = [
        sys.executable,
        "-m",
        "doc_forge",
        "offline-bundle",
        *sources,
        "--root",
        str(root),
        "--out",
        str(output),
    ]
    if dry_run:
        command.append("--dry-run")
    print(f"执行命令：{' '.join(command)}", flush=True)
    result = subprocess.run(
        command,
        cwd=current,
        env=environment,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    report = result.stdout + result.stderr
    print(f"实际返回码：{result.returncode}（预期 {expected}）", flush=True)
    for directory, original in originals.items():
        require(snapshot(directory) == original, f"CLI 改动了源文件字节或符号链接：{directory}")
    require(not observer.contacts, f"CLI 不应连接网络，实际连接为：{observer.contacts}")
    require(SECRET.decode("ascii") not in report, "CLI 报告泄露了根外文件内容。")
    require(
        result.returncode == expected,
        f"CLI 应返回 {expected}，实际返回 {result.returncode}：\n{report}",
    )
    print(report, end="" if report.endswith("\n") else "\n")
    return report


def verify_archive(output: Path, destination: Path, originals: dict[str, bytes]) -> None:
    require(output.is_file(), "成功命令没有生成 ZIP。")
    with zipfile.ZipFile(output) as archive:
        names = archive.namelist()
        require(len(names) == len(set(names)), "ZIP 中存在重复条目。")
        require(set(names) == set(originals), f"ZIP 收集范围不正确：{names}")
        for entry in archive.infolist():
            archive_path = PurePosixPath(entry.filename)
            require(
                not archive_path.is_absolute()
                and ".." not in archive_path.parts
                and "\\" not in entry.filename,
                f"ZIP 条目路径不安全：{entry.filename}",
            )
            require(stat.S_ISREG(entry.external_attr >> 16), f"ZIP 条目不是普通文件：{entry.filename}")
            require(archive.read(entry) == originals[entry.filename], f"ZIP 改动了原始字节：{entry.filename}")
        archive.extractall(destination)

    local_references = 0
    referenced_images: set[str] = set()
    for name in SOURCE_NAMES:
        document = destination / name
        require(not document.is_symlink(), f"解压后的文档不应为符号链接：{name}")
        for target in actual_images(document.read_bytes()):
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc:
                continue
            image = (document.parent / unquote(parsed.path, errors="strict")).resolve()
            require(image.is_relative_to(destination.resolve()), f"解压图片引用越界：{name} → {target}")
            image_name = image.relative_to(destination).as_posix()
            require(image_name in IMAGE_NAMES, f"解压后的图片引用未收集：{name} → {target}")
            require(not image.is_symlink(), f"解压后的图片不应为符号链接：{image_name}")
            require(image.read_bytes() == originals[image_name], f"解压后的图片字节不符：{image_name}")
            local_references += 1
            referenced_images.add(image_name)
    require(referenced_images == set(IMAGE_NAMES), "没有逐项验证所有本地图片。")
    require(local_references > len(IMAGE_NAMES), "重复图片引用未得到实际验证。")
    print(
        f"解压验收通过：{len(SOURCE_NAMES)} 份文档、{len(IMAGE_NAMES)} 张图片、"
        f"{local_references} 次本地图片引用；字节与引用均有效。",
        flush=True,
    )


def exercise(work: Path, observer: NetworkObserver) -> None:
    network = f"http://127.0.0.1:{observer.server_port}"
    root, outside, current = create_sources(work, network)
    temporary = work / "CLI临时文件"
    temporary.mkdir()
    environment = os.environ.copy()
    environment.update(
        {
            "TMPDIR": str(temporary),
            "TEMP": str(temporary),
            "TMP": str(temporary),
            "PYTHONPATH": str(ROOT),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUTF8": "1",
        }
    )
    source_states = {directory: snapshot(directory) for directory in (root, outside, current)}
    original_bytes = {name: (root / name).read_bytes() for name in (*SOURCE_NAMES, *IMAGE_NAMES)}

    def invoke(sources: tuple[str, ...], output: Path, *, expected: int = 0, dry_run: bool = False) -> str:
        return run_cli(
            sources,
            root=root,
            output=output,
            current=current,
            environment=environment,
            originals=source_states,
            observer=observer,
            expected=expected,
            dry_run=dry_run,
        )

    dry_output = work / "仅检查.zip"
    dry_report = invoke(SOURCE_NAMES, dry_output, dry_run=True)
    require(not dry_output.exists(), "--dry-run 不应生成 ZIP。")
    require("--dry-run" in dry_report, "只检查命令未说明不生成 ZIP。")

    output = work / "中文离线交付.zip"
    report = invoke((*SOURCE_NAMES, SOURCE_NAMES[0]), output)
    for expected in (
        "导出前检查清单",
        "Markdown 文档（3 项）",
        "本地图片（4 项）",
        "缺失图片（0 项）",
        "被拒绝资源（0 项）",
        "未打包链接",
        "正文链接目标未打包",
        "仅收集指定文档与实际图片",
        "附件",
        "network-page.html",
        "network-image.png",
        "protocol-image.png",
        "other-image.png",
        "data:image/png;base64,AA==",
        "不能保证完整离线阅读",
    ):
        require(expected in report, f"成功报告缺少预期说明：{expected}")
    verify_archive(output, work / "解压阅读", original_bytes)

    failures = (
        ("缺失", "缺失图片（1 项）"),
        ("根外", "超出指定根目录"),
        ("绝对路径", "绝对本地路径"),
        ("文件协议", "file:"),
        ("符号链接", "真实目标超出指定根目录"),
        ("响应式图片", "srcset"),
    )
    for name, expected_reason in failures:
        failed_output = work / f"失败不应交付-{name}.zip"
        failed_report = invoke((f"失败/{name}.md",), failed_output, expected=2)
        require(expected_reason in failed_report, f"失败报告没有指出{name}原因。")
        require(not failed_output.exists(), f"{name}失败后留下了假 ZIP。")

    failed_dry_output = work / "缺图仅检查.zip"
    invoke(("失败/缺失.md",), failed_dry_output, expected=2, dry_run=True)
    require(not failed_dry_output.exists(), "缺图 --dry-run 不应生成 ZIP。")

    for source in ("../根外隔离/秘密文档.md", str(outside / "秘密文档.md"), "失败/根外文档.md"):
        failed_source_output = work / "根外文档不应交付.zip"
        invoke((source,), failed_source_output, expected=2)
        require(not failed_source_output.exists(), "根外文档失败后留下了假 ZIP。")

    existing_output = work / "已有交付.zip"
    with zipfile.ZipFile(existing_output, "w") as archive:
        archive.writestr("原有交付.txt", "失败时必须保留原交付。")
    existing_bytes = existing_output.read_bytes()
    invoke(("失败/缺失.md",), existing_output, expected=2)
    require(existing_output.read_bytes() == existing_bytes, "缺图失败覆盖了原有 ZIP。")

    for source_output in (root / SOURCE_NAMES[0], root / IMAGE_NAMES[0], root / "附件/说明.txt"):
        invoke(SOURCE_NAMES, source_output, expected=2)

    symlink_output = work / "符号链接输出.zip"
    symlink_output.symlink_to(existing_output.name)
    invoke(SOURCE_NAMES, symlink_output, expected=2)
    require(symlink_output.is_symlink(), "失败命令替换了输出符号链接。")
    require(existing_output.read_bytes() == existing_bytes, "失败命令覆盖了输出符号链接的目标。")

    invoke(SOURCE_NAMES, existing_output)
    verify_archive(existing_output, work / "替换后解压", original_bytes)
    require(not tuple(temporary.iterdir()), "CLI 遗留了中间 ZIP 或其他临时文件。")


def main() -> int:
    temporary_root = os.environ.get("TMPDIR")
    require(bool(temporary_root), "请先设置 TMPDIR；本脚本不向默认临时目录写入文件。")
    require(Path(temporary_root).is_dir(), "TMPDIR 必须指向已存在的临时目录。")
    with tempfile.TemporaryDirectory(prefix="doc-forge-offline-bundle-", dir=temporary_root) as temporary:
        with NetworkObserver() as observer:
            worker = threading.Thread(target=observer.serve_forever, daemon=True)
            worker.start()
            try:
                exercise(Path(temporary), observer)
            finally:
                observer.shutdown()
                worker.join(timeout=5)
    print("离线资源包冒烟通过：真实 CLI、逐项解压图片、源字节不变、根外隔离与失败不交付。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        print(f"离线资源包冒烟失败：{error}", file=sys.stderr)
        raise SystemExit(1) from error
