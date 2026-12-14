#!/usr/bin/env python3
"""Exercise split-chapters through an installed doc-forge CLI."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "split-chapters"
FIXTURE = EXAMPLE / "输入"
SOURCE_NAME = "北岸巡护指南.md"
IMAGE_NAME = "北岸路线.svg"
EXPECTED_TITLES = ("路线概览", "行前准备", "现场记录", "行前准备")
FAKE_HEADING = "## 这只是示例代码中的伪标题"
CODE_SAMPLE = f"```markdown\n{FAKE_HEADING}\n```"
FENCE_RE = re.compile(r" {0,3}(`{3,}|~{3,})")
HEADING_RE = re.compile(r" {0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
LINK_RE = re.compile(r"(?<!!)\[[^\]\r\n]*\]\(([^)\r\n]+)\)")
IMAGE_RE = re.compile(r"!\[[^\]\r\n]*\]\(([^)\r\n]+)\)")
PREVIEW_CHAPTER_RE = re.compile(r"^第 \d+ 章：(.+?) → (chapters/\S+)$", re.MULTILINE)


def snapshot(root: Path) -> dict[str, bytes | None]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    }


def run_cli(
    executable: Path | str,
    args: tuple[str, ...],
    *,
    env: dict[str, str],
    expected: int = 0,
) -> subprocess.CompletedProcess[str]:
    command = [str(executable), "split-chapters", *args]
    print(f"$ {' '.join(command)}")
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
        )
    except FileNotFoundError as error:
        raise RuntimeError(
            "无法执行 doc-forge split-chapters；请安装 doc-forge，或使用 --cold-start。"
        ) from error
    output = result.stdout + result.stderr
    if output:
        print(output, end="" if output.endswith("\n") else "\n")
    if result.returncode != expected:
        raise RuntimeError(
            f"命令退出码应为 {expected}，实际为 {result.returncode}。"
        )
    return result


def make_cold_start_cli(work: Path, env: dict[str, str]) -> Path:
    virtualenv = work / "venv"
    cache = work / "cache"
    temporary = work / "tmp"
    cache.mkdir()
    temporary.mkdir()
    install_env = env.copy()
    install_env.update(
        {
            "TMPDIR": str(temporary),
            "PIP_CACHE_DIR": str(cache / "pip"),
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PIP_NO_INPUT": "1",
            "UV_CACHE_DIR": str(cache / "uv"),
        }
    )
    install_env.pop("PYTHONPATH", None)
    install_env.pop("PYTHONHOME", None)
    install_env.pop("VIRTUAL_ENV", None)

    create = subprocess.run(
        [sys.executable, "-m", "venv", str(virtualenv)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=install_env,
    )
    if create.returncode:
        raise RuntimeError(f"创建隔离虚拟环境失败：\n{create.stdout}{create.stderr}")

    python = virtualenv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    install = subprocess.run(
        [str(python), "-m", "pip", "install", str(ROOT)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=install_env,
    )
    if install.returncode:
        raise RuntimeError(f"在隔离虚拟环境中安装项目失败：\n{install.stdout}{install.stderr}")

    executable = virtualenv / ("Scripts/doc-forge.exe" if os.name == "nt" else "bin/doc-forge")
    if not executable.is_file():
        raise RuntimeError(f"安装后没有找到 CLI 可执行文件：{executable}")
    print(f"冷启动 CLI 已安装到隔离环境：{virtualenv}")
    return executable


def markdown_lines_outside_fences(text: str) -> list[str]:
    visible: list[str] = []
    fence_character: str | None = None
    fence_length = 0
    for line in text.splitlines():
        fence_match = FENCE_RE.match(line)
        if fence_match:
            marker = fence_match.group(1)
            if fence_character is None:
                fence_character = marker[0]
                fence_length = len(marker)
            elif marker[0] == fence_character and len(marker) >= fence_length:
                fence_character = None
                fence_length = 0
            continue
        if fence_character is None:
            visible.append(line)
    return visible


def slugify_heading(title: str) -> str:
    parts: list[str] = []
    for character in unicodedata.normalize("NFKC", title).casefold():
        decomposed = unicodedata.normalize("NFKD", character)
        ascii_character = decomposed.encode("ascii", "ignore").decode()
        if ascii_character and ascii_character.isalnum():
            parts.append(ascii_character)
        elif unicodedata.category(character)[0] in {"L", "N"}:
            parts.append(character)
        else:
            parts.append("-")
    return re.sub(r"-+", "-", "".join(parts)).strip("-") or "section"


def heading_slugs(path: Path) -> set[str]:
    headings: set[str] = set()
    for line in markdown_lines_outside_fences(path.read_text(encoding="utf-8")):
        match = HEADING_RE.match(line)
        if not match:
            continue
        base = slugify_heading(match.group(2).strip())
        candidate = base
        count = 1
        while candidate in headings:
            candidate = f"{base}-{count}"
            count += 1
        headings.add(candidate)
    return headings


def local_links(text: str) -> list[str]:
    return [
        match.group(1).strip().strip("<>")
        for line in markdown_lines_outside_fences(text)
        for match in LINK_RE.finditer(line)
    ]


def check_markdown_links(output: Path) -> int:
    cross_chapter_links = 0
    markdown_files = sorted(output.rglob("*.md"))
    if len(markdown_files) != len(EXPECTED_TITLES) + 1:
        raise RuntimeError(f"预期生成 4 个章节和 index.md，实际文件为：{markdown_files}")

    for markdown_file in markdown_files:
        text = markdown_file.read_text(encoding="utf-8")
        for href in local_links(text):
            parsed = urlsplit(href)
            if parsed.scheme or parsed.netloc:
                continue
            target_path = unquote(parsed.path)
            if target_path.startswith("/"):
                target = output / target_path.lstrip("/")
            elif target_path:
                target = markdown_file.parent / target_path
            else:
                target = markdown_file
            target = target.resolve()
            if not target.is_file():
                raise RuntimeError(f"Markdown 链接目标不存在：{markdown_file} → {href}")
            if markdown_file.parent.name == "chapters" and target.parent.name == "chapters":
                if target != markdown_file:
                    cross_chapter_links += 1
            if parsed.fragment and target.suffix.lower() in {".md", ".markdown", ".mdown"}:
                fragment = unquote(parsed.fragment)
                if fragment not in heading_slugs(target):
                    raise RuntimeError(
                        f"Markdown 锚点不存在：{markdown_file} → {href}（{target}）"
                    )

    if cross_chapter_links < 2:
        raise RuntimeError(f"预期至少有 2 个可解析的跨章节链接，实际为 {cross_chapter_links} 个。")
    return cross_chapter_links


def check_images(output: Path, original_image: bytes) -> None:
    image_links: list[tuple[Path, str]] = []
    for markdown_file in output.rglob("*.md"):
        text = "\n".join(markdown_lines_outside_fences(markdown_file.read_text(encoding="utf-8")))
        image_links.extend((markdown_file, match.group(1).strip().strip("<>")) for match in IMAGE_RE.finditer(text))
    if len(image_links) != 1:
        raise RuntimeError(f"预期章节中有 1 个本地图片链接，实际为 {len(image_links)} 个。")

    markdown_file, href = image_links[0]
    parsed = urlsplit(href)
    if parsed.scheme or parsed.netloc or not parsed.path:
        raise RuntimeError(f"拆分后的图片链接不是本地文件路径：{href}")
    image_path = (markdown_file.parent / unquote(parsed.path)).resolve()
    if not image_path.is_file() or image_path.read_bytes() != original_image:
        raise RuntimeError(f"拆分后的图片不存在或内容发生变化：{href}")


def check_output(output: Path, source_image: bytes, preview_paths: list[str]) -> None:
    chapter_paths = sorted(output.glob("chapters/*.md"))
    if len(chapter_paths) != 4:
        raise RuntimeError(f"预期有 4 个章节文件，实际有 {len(chapter_paths)} 个。")
    if len({path.name.casefold() for path in chapter_paths}) != 4:
        raise RuntimeError("重复章节标题没有生成互不冲突的输出文件名。")
    if sorted(path.relative_to(output).as_posix() for path in chapter_paths) != sorted(preview_paths):
        raise RuntimeError("应用结果中的章节文件与预览计划不一致。")

    index = output / "index.md"
    image = output / "assets" / IMAGE_NAME
    if not index.is_file() or not image.is_file():
        raise RuntimeError("应用结果缺少 index.md 或本地图片资源。")
    index_links = local_links(index.read_text(encoding="utf-8"))
    if len(index_links) != 4:
        raise RuntimeError(f"目录页应包含 4 个章节链接，实际为 {len(index_links)} 个。")

    documents = [path.read_text(encoding="utf-8") for path in chapter_paths]
    combined = "\n".join(documents)
    if combined.count(CODE_SAMPLE) != 1:
        raise RuntimeError("代码围栏中的伪标题没有原样保留。")
    generated_headings = [
        match.group(2).strip()
        for document in documents
        for line in markdown_lines_outside_fences(document)
        if (match := HEADING_RE.match(line))
    ]
    if FAKE_HEADING in generated_headings:
        raise RuntimeError("代码围栏中的伪标题被误当作真实章节标题。")

    cross_chapter_links = check_markdown_links(output)
    check_images(output, source_image)
    print(f"验证了目录、{cross_chapter_links} 个跨章节链接和本地图片资源。")


def check_conflict(
    executable: Path | str,
    work: Path,
    source: Path,
    source_before: dict[str, bytes | None],
    source_bytes: bytes,
    first_chapter: str,
    env: dict[str, str],
) -> None:
    conflict_output = work / "conflict-output"
    sentinel = conflict_output / first_chapter
    sentinel.parent.mkdir(parents=True)
    sentinel_bytes = "保留已有目标文件\n".encode("utf-8")
    sentinel.write_bytes(sentinel_bytes)
    before = snapshot(conflict_output)

    result = run_cli(
        executable,
        (str(source), "--out", str(conflict_output), "--level", "2", "--apply"),
        env=env,
        expected=2,
    )
    if "输出目标已存在" not in result.stderr:
        raise RuntimeError("目标冲突时没有报告输出目标已存在。")
    if snapshot(conflict_output) != before:
        raise RuntimeError("目标冲突时已有输出或其他文件被覆盖、改写。")
    if source.read_bytes() != source_bytes or snapshot(source.parent) != source_before:
        raise RuntimeError("目标冲突时来源文档或图片被改写。")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cold-start", action="store_true", help="在 TMPDIR 内新建虚拟环境并安装项目")
    parser.add_argument("--output", type=Path, required=True, help="章节拆分输出目录（必须尚不存在）")
    args = parser.parse_args()

    if not FIXTURE.is_dir():
        raise RuntimeError(f"找不到拆分示例夹具：{FIXTURE}")

    tmpdir = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).expanduser().resolve()
    tmpdir.mkdir(parents=True, exist_ok=True)
    output = args.output.expanduser().resolve()
    if output.exists() or output.is_symlink():
        raise RuntimeError(f"输出路径已存在；请使用一个尚不存在的路径：{output}")
    output.parent.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["TMPDIR"] = str(tmpdir)
    env["PYTHONUTF8"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    env.pop("VIRTUAL_ENV", None)

    with tempfile.TemporaryDirectory(prefix="doc-forge-split-chapters-", dir=tmpdir) as temporary:
        work = Path(temporary).resolve()
        root = shutil.copytree(FIXTURE, work / "输入")
        source = root / SOURCE_NAME
        source_image_path = root / "assets" / IMAGE_NAME
        if not source.is_file() or not source_image_path.is_file():
            raise RuntimeError("拆分示例夹具缺少预期 Markdown 文件或图片资源。")
        source_before = snapshot(root)
        source_bytes = source.read_bytes()
        source_image = source_image_path.read_bytes()

        if args.cold_start:
            executable: Path | str = make_cold_start_cli(work, env)
        else:
            installed_cli = shutil.which("doc-forge")
            if installed_cli is None:
                raise RuntimeError("找不到 doc-forge 命令；请安装项目或使用 --cold-start。")
            executable = installed_cli

        preview_output = run_cli(
            executable,
            (str(source), "--out", str(output), "--level", "2"),
            env=env,
        )
        preview = preview_output.stdout + preview_output.stderr
        chapters = PREVIEW_CHAPTER_RE.findall(preview)
        titles = [title for title, _ in chapters]
        preview_paths = [path for _, path in chapters]
        if tuple(titles) != EXPECTED_TITLES:
            raise RuntimeError(f"预览章节标题或顺序不符：{titles}")
        if len(set(preview_paths)) != 4:
            raise RuntimeError("预览没有为重名章节分配互不冲突的文件名。")
        if not output.exists() and snapshot(root) == source_before:
            print("预览未创建输出目录，源文档和图片保持不变。")
        else:
            raise RuntimeError("预览改动了源文件，或意外创建了输出目录。")

        run_cli(
            executable,
            (str(source), "--out", str(output), "--level", "2", "--apply"),
            env=env,
        )
        if source.read_bytes() != source_bytes or snapshot(root) != source_before:
            raise RuntimeError("拆分应用改写了输入文档或源图片。")
        check_output(output, source_image, preview_paths)
        check_conflict(
            executable,
            work,
            source,
            source_before,
            source_bytes,
            preview_paths[0],
            env,
        )
        print(f"split-chapters 冒烟验证通过：{output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
