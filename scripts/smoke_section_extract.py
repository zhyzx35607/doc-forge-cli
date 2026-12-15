"""通过真实安装的 CLI 验证章节提取，所有临时文件均放在 TMPDIR 中。"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PureWindowsPath
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
BACKTICK_SAMPLE = """```markdown
## Fake Fenced Heading
[Fenced link](missing-fenced.md#not-a-heading)
![Fenced image](missing-fenced.svg)
[Fenced reference][missing-fenced-reference]
[fake-definition]: missing-fenced-definition.txt
```
"""
TILDE_SAMPLE = """~~~~text
### Fake Tilde Heading
[Tilde link](missing-tilde.md#not-a-heading)
![Tilde image](missing-tilde.svg)
~~~~
"""
INLINE_SAMPLE = "`[Inline code link](missing-inline.md#not-a-heading)`"
INDENTED_SAMPLE = "    ## Fake Indented Heading\n    [Indented link](missing-indented.md)\n"
SOURCE_TEXT = f"""# Field Handbook

PREFACE_BODY_ONLY

## Before

BEFORE_BODY_ONLY

## Repeat

FIRST_PARENT_ONLY

交接前需要核对现场信息，所有交接内容应保持完整。

第二段记录负责人员及下一班次应继续的事项。

![Inline map](assets/room%20map.svg?raw=1#overview)
![Reference map][map-ref]
[Inline notes](attachments/shift%20notes.txt?download=1#record)
[Reference notes][notes-ref]
[Inline related](related.md?mode=plain#related-target)
[Reference related][related-ref]
[Selected detail](#deep-detail)
[Selected file detail](handbook.md#deep-detail)
[Omitted section](#outside)
[Reference selected][selected-ref]
[Reference omitted][outside-ref]
[External guide](https://example.invalid/guide?q=1#topic)

> 引用块中的图片、附件和正文应一并保留。
>
> ![Quoted map](
>   assets/room%20map.svg?raw=3#quoted
> )
> [Quoted notes](
>   attachments/shift%20notes.txt?download=3#quoted
> )

### Checklist

FIRST_CHILD_ONLY

#### Deep Detail

FIRST_DEEP_ONLY

### Other Child

FIRST_OTHER_CHILD_ONLY

行内代码必须原样保留：{INLINE_SAMPLE}。

{BACKTICK_SAMPLE}
{TILDE_SAMPLE}
{INDENTED_SAMPLE}
## Outside

OUTSIDE_BODY_ONLY

[map-ref]: <assets/room%20map.svg?raw=2#reference> "Map title"
[notes-ref]: <attachments/shift%20notes.txt?download=2#reference> "Notes title"
[related-ref]: related.md?mode=reference#related-target "Related title"
[selected-ref]: #deep-detail
[outside-ref]: #outside
[unused]: missing-unused-reference.txt "UNUSED_REFERENCE_ONLY"

## Repeat

SECOND_PARENT_ONLY

### Checklist

SECOND_CHILD_ONLY

This checklist keeps its surrounding prose and punctuation.

[Self](#checklist-1)
[Omitted first parent](#repeat)

## !!!

FALLBACK_FIRST_ONLY

## ???

FALLBACK_SECOND_ONLY

Questions remain part of the selected chapter body.

## Tail

TAIL_BODY_ONLY
"""
SOURCE_IDS = (
    "field-handbook",
    "before",
    "repeat",
    "checklist",
    "deep-detail",
    "other-child",
    "outside",
    "repeat-1",
    "checklist-1",
    "section",
    "section-1",
    "tail",
)
BODY_MARKERS = (
    "PREFACE_BODY_ONLY",
    "BEFORE_BODY_ONLY",
    "FIRST_PARENT_ONLY",
    "FIRST_CHILD_ONLY",
    "FIRST_DEEP_ONLY",
    "FIRST_OTHER_CHILD_ONLY",
    "OUTSIDE_BODY_ONLY",
    "SECOND_PARENT_ONLY",
    "SECOND_CHILD_ONLY",
    "FALLBACK_FIRST_ONLY",
    "FALLBACK_SECOND_ONLY",
    "TAIL_BODY_ONLY",
)
FIRST_MARKERS = BODY_MARKERS[2:6]
FIRST_SECTION_TEXT = SOURCE_TEXT[
    SOURCE_TEXT.index("## Repeat\n") : SOURCE_TEXT.index("## Outside\n")
]
REQUIRED_DEFINITIONS = SOURCE_TEXT[
    SOURCE_TEXT.index("[map-ref]:") : SOURCE_TEXT.index("[unused]:")
]
SECOND_CHILD_TEXT = SOURCE_TEXT[
    SOURCE_TEXT.index("### Checklist\n", SOURCE_TEXT.index("SECOND_PARENT_ONLY")) : SOURCE_TEXT.index("## !!!\n")
]
FALLBACK_SECOND_TEXT = SOURCE_TEXT[
    SOURCE_TEXT.index("## ???\n") : SOURCE_TEXT.index("## Tail\n")
]
INLINE_BODY_TARGET_RE = re.compile(
    r"(\[(?:Inline map|Inline notes|Inline related|Selected detail|Selected file detail|"
    r"Omitted section|Quoted map|Quoted notes|Self|Omitted first parent)\]"
    r"\([ \t\r\n>]*<?)[^>\s)]+"
)
REFERENCE_BODY_TARGET_RE = re.compile(
    r"(^\[(?:map-ref|notes-ref|related-ref|selected-ref|outside-ref)\]:[ \t]*<?)[^>\s]+",
    re.MULTILINE,
)
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def snapshot(root: Path) -> dict[str, tuple[str, str]]:
    entries = {".": ("directory", "")}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            entries[relative] = ("symlink", os.readlink(path))
        elif path.is_dir():
            entries[relative] = ("directory", "")
        else:
            entries[relative] = ("file", hashlib.sha256(path.read_bytes()).hexdigest())
    return entries


def run_command(
    command: list[str],
    work: Path,
    environment: dict[str, str],
    *,
    expected_status: int = 0,
    quiet: bool = False,
) -> subprocess.CompletedProcess[str]:
    if not quiet:
        print(f"执行命令：{shlex.join(command)}", flush=True)
    result = subprocess.run(
        command,
        cwd=work,
        check=False,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        stdin=subprocess.DEVNULL,
    )
    output = result.stdout + result.stderr
    require(
        result.returncode == expected_status,
        f"命令退出码应为 {expected_status}，实际为 {result.returncode}："
        f"{shlex.join(command)}\n{output}",
    )
    if not quiet and output:
        print(output, end="" if output.endswith("\n") else "\n")
    return result


def cli_environment(work: Path, clean_install: bool) -> tuple[dict[str, str], str]:
    environment = os.environ.copy()
    temporary = work / "temporary"
    temporary.mkdir()
    environment.update(
        {
            "TMPDIR": str(temporary),
            "TEMP": str(temporary),
            "TMP": str(temporary),
            "PIP_CACHE_DIR": str(work / "cache" / "pip"),
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PIP_NO_INPUT": "1",
            "UV_CACHE_DIR": str(work / "cache" / "uv"),
            "XDG_CACHE_HOME": str(work / "cache"),
            "PYTHONPYCACHEPREFIX": str(work / "cache" / "python"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
            "PYTHONUTF8": "1",
        }
    )
    for variable in ("PYTHONPATH", "PYTHONHOME"):
        environment.pop(variable, None)
    for variable in ("PIP_TARGET", "PIP_PREFIX", "PIP_ROOT", "PIP_USER"):
        environment.pop(variable, None)

    if clean_install:
        print("正在 TMPDIR 中创建独立虚拟环境并安装当前仓库。", flush=True)
        virtualenv = work / "venv"
        environment.pop("VIRTUAL_ENV", None)
        run_command(
            [sys.executable, "-m", "venv", str(virtualenv)],
            work,
            environment,
            quiet=True,
        )
        installation_source = work / "installation-source"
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
    return environment, executable


def listed_id(listing: str, expected: str) -> str:
    match = re.search(r"(?<![\w-])" + re.escape(expected) + r"(?![\w-])", listing)
    require(match is not None, f"章节列表缺少唯一选择 ID：{expected}\n{listing}")
    return match.group(0)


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
    require(not fence_marker, "导出的代码围栏没有闭合。")
    return "\n".join(visible)


def inline_target(text: str, label: str, *, image: bool = False) -> str:
    prefix = "!" if image else r"(?<!!)"
    pattern = prefix + re.escape(f"[{label}]") + r"\([ \t\r\n>]*(?:<([^>\n]+)>|([^\s)]+))"
    match = re.search(pattern, text)
    require(match is not None, f"输出缺少内联链接：{label}")
    return match.group(1) or match.group(2)


def reference_target(text: str, identifier: str) -> str:
    pattern = (
        r"^ {0,3}\["
        + re.escape(identifier)
        + r"\]:[ \t]*(?:<([^>\n]+)>|(\S+))"
    )
    match = re.search(pattern, text, re.MULTILINE)
    require(match is not None, f"输出缺少必需的引用定义：{identifier}")
    return match.group(1) or match.group(2)


def readable_target(output: Path, destination: str) -> tuple[Path, bytes]:
    parsed = urlsplit(destination)
    require(not parsed.scheme and not parsed.netloc, f"本地链接意外变成外部 URL：{destination}")
    require(bool(parsed.path), f"文件链接缺少路径：{destination}")
    decoded_path = unquote(parsed.path)
    require(
        not Path(decoded_path).is_absolute() and not PureWindowsPath(decoded_path).is_absolute(),
        f"本地链接使用了绝对路径：{destination}",
    )
    target = (output.parent / decoded_path).resolve()
    require(target.is_file(), f"从输出位置无法打开链接：{destination}（{target}）")
    return target, target.read_bytes()


def check_markers(text: str, expected: tuple[str, ...]) -> None:
    for marker in BODY_MARKERS:
        expected_count = 1 if marker in expected else 0
        require(
            text.count(marker) == expected_count,
            f"正文选择、章节边界或去重不正确：{marker} 应出现 {expected_count} 次。",
        )
    positions = [text.index(marker) for marker in expected]
    require(positions == sorted(positions), "章节输出没有保持源文档顺序。")


def check_body(text: str, expected: str) -> None:
    # 资源和锚点另行逐项验证，此处只屏蔽这些目标，逐字核对其余完整正文。
    for pattern in (INLINE_BODY_TARGET_RE, REFERENCE_BODY_TARGET_RE):
        text = pattern.sub(r"\g<1>LINK_TARGET", text)
        expected = pattern.sub(r"\g<1>LINK_TARGET", expected)
    require(
        text.strip() == expected.strip(),
        f"导出的完整正文与预期不一致。\n预期：{expected!r}\n实际：{text!r}",
    )


def check_first_resources(output: Path, source: Path, text: str) -> set[Path]:
    visible = outside_fences(text)
    resource_directories: set[Path] = set()
    for destination, query, fragment in (
        (inline_target(visible, "Inline map", image=True), "raw=1", "overview"),
        (reference_target(visible, "map-ref"), "raw=2", "reference"),
        (inline_target(visible, "Quoted map", image=True), "raw=3", "quoted"),
    ):
        target, contents = readable_target(output, destination)
        image = source.parent / "assets" / "room map.svg"
        require(target != image.resolve(), "导出图片仍指向源图片，没有生成独立副本。")
        require(contents == image.read_bytes(), "复制后的图片字节与源图片不一致。")
        require(target.is_relative_to(output.parent.resolve()), "图片没有复制到输出文件旁。")
        relative = target.relative_to(output.parent.resolve())
        require(len(relative.parts) >= 2, "图片没有放入输出专属资源子目录。")
        resource_directories.add(output.parent.resolve() / relative.parts[0])
        parsed = urlsplit(destination)
        require((parsed.query, parsed.fragment) == (query, fragment), "图片查询或片段丢失。")

    for destination, original, query, fragment in (
        (
            inline_target(visible, "Inline notes"),
            source.parent / "attachments" / "shift notes.txt",
            "download=1",
            "record",
        ),
        (
            reference_target(visible, "notes-ref"),
            source.parent / "attachments" / "shift notes.txt",
            "download=2",
            "reference",
        ),
        (
            inline_target(visible, "Quoted notes"),
            source.parent / "attachments" / "shift notes.txt",
            "download=3",
            "quoted",
        ),
        (
            inline_target(visible, "Inline related"),
            source.parent / "related.md",
            "mode=plain",
            "related-target",
        ),
        (
            reference_target(visible, "related-ref"),
            source.parent / "related.md",
            "mode=reference",
            "related-target",
        ),
    ):
        target, contents = readable_target(output, destination)
        require(target == original.resolve(), "普通文件或 Markdown 链接没有重定位回原文件。")
        require(contents == original.read_bytes(), "从输出位置读取的相对链接内容不正确。")
        parsed = urlsplit(destination)
        require((parsed.query, parsed.fragment) == (query, fragment), "文件链接查询或片段丢失。")

    for destination in (
        inline_target(visible, "Selected detail"),
        inline_target(visible, "Selected file detail"),
        reference_target(visible, "selected-ref"),
    ):
        parsed = urlsplit(destination)
        require(not parsed.path and parsed.fragment == "deep-detail", "已选标题未链接到输出锚点。")
    for destination in (
        inline_target(visible, "Omitted section"),
        reference_target(visible, "outside-ref"),
    ):
        target, contents = readable_target(output, destination)
        require(target == source and contents == source.read_bytes(), "未选章节没有回链完整源文档。")
        require(urlsplit(destination).fragment == "outside", "未选章节回链的锚点不正确。")

    require(
        inline_target(visible, "External guide") == "https://example.invalid/guide?q=1#topic",
        "外部链接被意外改写。",
    )
    for reference in ("map-ref", "notes-ref", "related-ref", "selected-ref", "outside-ref"):
        require(f"][{reference}]" in visible, f"引用式链接语法未保留：{reference}")
        require(visible.count(f"[{reference}]:") == 1, f"必需引用定义被重复导出：{reference}")
    require("[unused]:" not in text and "UNUSED_REFERENCE_ONLY" not in text, "未用引用定义泄出。")
    for sample in (BACKTICK_SAMPLE, TILDE_SAMPLE, INLINE_SAMPLE, INDENTED_SAMPLE):
        require(sample in text, "代码围栏、缩进代码或行内代码被改写。")
    return resource_directories


def smoke(work: Path, environment: dict[str, str], executable: str) -> None:
    fixture = work / "fixture"
    source_root = fixture / "input"
    source_root.mkdir(parents=True)
    source = source_root / "handbook.md"
    source.write_text(SOURCE_TEXT, encoding="utf-8-sig")
    require(source.read_bytes().startswith(b"\xef\xbb\xbf"), "样稿缺少 UTF-8 BOM。")
    image = source_root / "assets" / "room map.svg"
    image.parent.mkdir()
    image.write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"><title>Room map</title></svg>')
    attachment = source_root / "attachments" / "shift notes.txt"
    attachment.parent.mkdir()
    attachment.write_bytes(b"Shift notes: keep these original bytes.\n")
    (source_root / "related.md").write_text("# Related Target\n\nRelated original bytes.\n", encoding="utf-8")
    source_hashes = snapshot(source_root)

    def invoke(*arguments: str, expected_status: int = 0) -> subprocess.CompletedProcess[str]:
        return run_command(
            [executable, "extract-sections", *arguments],
            work,
            environment,
            expected_status=expected_status,
        )

    def rejected(*arguments: str) -> None:
        before = snapshot(fixture)
        try:
            invoke(*arguments, expected_status=2)
        finally:
            require(snapshot(fixture) == before, "失败命令修改了源文件、输出或目录结构。")

    try:
        fixture_before = snapshot(fixture)
        listing = invoke(str(source)).stdout
        explicit_listing = invoke(str(source), "--list").stdout
        require(listing == explicit_listing, "默认列表与 --list 的输出不一致。")
        require(snapshot(fixture) == fixture_before, "列出章节创建或修改了文件。")
        identifiers = {identifier: listed_id(listing, identifier) for identifier in SOURCE_IDS}
        for fake_heading in ("Fake Fenced Heading", "Fake Tilde Heading", "Fake Indented Heading"):
            require(fake_heading not in listing, f"代码中的伪标题进入章节列表：{fake_heading}")

        first = fixture / "delivery" / "first.md"
        result = invoke(str(source), "--section", identifiers["repeat"], "--out", str(first))
        first_text = first.read_text(encoding="utf-8")
        check_markers(first_text, FIRST_MARKERS)
        first_resources = check_first_resources(first, source, first_text)
        check_body(first_text, REQUIRED_DEFINITIONS + "\n" + FIRST_SECTION_TEXT)
        require("警告" in result.stdout + result.stderr and "#outside" in result.stdout + result.stderr, "未选章节缺少中文警告。")
        first_listing = invoke(str(first), "--list").stdout
        for identifier in ("repeat", "checklist", "deep-detail", "other-child"):
            listed_id(first_listing, identifier)

        child = fixture / "delivery" / "nested" / "checks.md"
        invoke(str(source), "--section", identifiers["checklist-1"], "--out", str(child))
        child_text = child.read_text(encoding="utf-8")
        check_markers(child_text, ("SECOND_CHILD_ONLY",))
        child_anchor = listed_id(invoke(str(child), "--list").stdout, "checklist")
        require(inline_target(child_text, "Self") == f"#{child_anchor}", "重名子标题单独导出后没有重映射锚点。")
        omitted, omitted_bytes = readable_target(child, inline_target(child_text, "Omitted first parent"))
        require(omitted == source and omitted_bytes == source.read_bytes(), "子标题中的未选父章节回链不可读取。")
        check_body(child_text, SECOND_CHILD_TEXT)

        combined = fixture / "delivery" / "combined.md"
        invoke(
            str(source),
            "--section", identifiers["checklist-1"],
            "--section", identifiers["repeat"],
            "--section", identifiers["checklist"],
            "--section", identifiers["repeat"],
            "--out", str(combined),
        )
        combined_text = combined.read_text(encoding="utf-8")
        check_markers(combined_text, (*FIRST_MARKERS, "SECOND_CHILD_ONLY"))
        combined_resources = check_first_resources(combined, source, combined_text)
        require(first_resources.isdisjoint(combined_resources), "两个输出共用了资源目录，未生成输出专属副本。")
        combined_anchor = listed_id(invoke(str(combined), "--list").stdout, "checklist-1")
        require(inline_target(combined_text, "Self") == f"#{combined_anchor}", "多章导出的重名锚点不正确。")
        check_body(
            combined_text,
            REQUIRED_DEFINITIONS + "\n" + FIRST_SECTION_TEXT + "\n\n" + SECOND_CHILD_TEXT,
        )

        repeated = fixture / "delivery" / "repeated.md"
        invoke(str(source), "--section", identifiers["checklist-1"], "--section", identifiers["checklist-1"], "--out", str(repeated))
        repeated_text = repeated.read_text(encoding="utf-8")
        check_markers(repeated_text, ("SECOND_CHILD_ONLY",))
        check_body(repeated_text, SECOND_CHILD_TEXT)
        fallback = fixture / "delivery" / "fallback.md"
        invoke(str(source), "--section", identifiers["section-1"], "--out", str(fallback))
        fallback_text = fallback.read_text(encoding="utf-8")
        check_markers(fallback_text, ("FALLBACK_SECOND_ONLY",))
        check_body(fallback_text, FALLBACK_SECOND_TEXT)

        blocked = fixture / "must-not-exist" / "nested" / "failed.md"
        rejected()
        rejected(str(source), "--section")
        rejected(str(source), "--out")
        rejected(str(source), "--section", identifiers["repeat"])
        rejected(str(source), "--out", str(blocked))
        for invalid in ("", "   ", "not-an-existing-section"):
            rejected(str(source), "--section", invalid, "--out", str(blocked))
        rejected(str(source), "--list", "--section", identifiers["repeat"])
        rejected(str(source), "--list", "--out", str(blocked))
        rejected(str(source), "--list", "--section", identifiers["repeat"], "--out", str(blocked))
        rejected(str(source), "--section", identifiers["repeat"], "--out", str(source))
        rejected(str(source), "--section", identifiers["repeat"], "--out", str(first))
        rejected(str(source_root / "missing.md"), "--list")
        alias = fixture / "delivery" / "source-alias.md"
        try:
            alias.symlink_to(source)
        except (NotImplementedError, OSError) as error:
            print(f"当前平台不支持符号链接，跳过源别名检查：{error}")
        else:
            rejected(str(source), "--section", identifiers["repeat"], "--out", str(alias))
    finally:
        require(snapshot(source_root) == source_hashes, "章节提取改动了源目录结构或源文件 SHA-256。")
    print("章节提取冒烟验证通过：真实 CLI、BOM、完整正文、单章与多章、去重与边界、链接与图片、失败无写入、源 SHA-256 均通过。")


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
        with tempfile.TemporaryDirectory(prefix="doc-forge-extract-", dir=temporary_root) as temporary:
            work = Path(temporary)
            environment, executable = cli_environment(work, arguments.clean_install)
            smoke(work, environment, executable)
    except (OSError, RuntimeError, UnicodeError, ValueError) as error:
        parser.exit(1, f"章节提取冒烟验证失败：{error}\n")


if __name__ == "__main__":
    main()
