from __future__ import annotations

import os
import socket
import stat
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

import pytest
from markdown_it import MarkdownIt

from doc_forge.offline_bundle import inspect_bundle, write_bundle


class _ImageSources(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.sources: list[str] = []

    def handle_starttag(self, tag: str, attributes: list[tuple[str, str | None]]) -> None:
        source = dict(attributes).get("src")
        if tag == "img" and source:
            self.sources.append(source)


def _read_archive(output: Path) -> dict[str, bytes]:
    with ZipFile(output) as archive:
        entries = archive.infolist()
        assert archive.testzip() is None
        assert len(entries) == len({entry.filename for entry in entries})
        for entry in entries:
            path = PurePosixPath(entry.filename)
            assert not path.is_absolute() and ".." not in path.parts
            assert "\\" not in entry.filename
            assert not entry.is_dir()
            assert not stat.S_ISLNK(entry.external_attr >> 16)
        return {entry.filename: archive.read(entry) for entry in entries}


def _assert_extracted_images(output: Path, destination: Path, documents: set[str]) -> None:
    with ZipFile(output) as archive:
        archive.extractall(destination)
    for relative in documents:
        document = destination / relative
        parser = _ImageSources()
        parser.feed(MarkdownIt("commonmark", {"html": True}).render(document.read_text("utf-8")))
        assert parser.sources
        for source in parser.sources:
            target = urlsplit(source)
            assert not target.scheme and not target.netloc
            image = (document.parent / unquote(target.path)).resolve()
            assert image.is_relative_to(destination.resolve())
            assert image.is_file() and not image.is_symlink()


def _run_bundle(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "doc_forge.cli", "offline-bundle", *arguments],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


@pytest.fixture
def bundle_root(tmp_path: Path) -> Path:
    root = tmp_path / "中文资料"
    files = {
        "入口.md": (
            "# 离线手册\r\n\r\n"
            '![首页流程](图片/流程%20图.svg "首页标题")\r\n\r\n'
            "[选定指南](章节/嵌套/指南.md)\r\n\r\n"
            "[未选文档](章节/不选择.md)\r\n\r\n"
            "[原件附件](附件/原件.bin)\r\n"
        ).encode("utf-8"),
        "章节/嵌套/指南.md": (
            "# 嵌套指南\n\n"
            '![嵌套流程](../../图片/流程%20图.svg "图片标题")\n\n'
            "![第一次引用][流程] ![重复引用][流程]\n\n"
            "![缩写] ![折叠][]\n\n"
            "![百分号](../../图片/%E7%99%BE%E5%88%86%E6%AF%94%25.svg)\n\n"
            "![嵌套括号](../../图片/步骤(1).svg)\n\n"
            '[流程]: ../../图片/流程%20图.svg "引用标题"\n'
            "[缩写]: ../../图片/流程%20图.svg\n"
            "[折叠]: ../../图片/流程%20图.svg\n"
        ).encode("utf-8"),
        "章节/不选择.md": "# 不递归打包\n\n![缺失图片](不存在.svg)\n".encode("utf-8"),
        "图片/流程 图.svg": '<svg xmlns="http://www.w3.org/2000/svg"><title>流程图</title></svg>\r\n'.encode("utf-8"),
        "图片/百分比%.svg": '<svg xmlns="http://www.w3.org/2000/svg"><title>百分比</title></svg>\n'.encode("utf-8"),
        "图片/步骤(1).svg": '<svg xmlns="http://www.w3.org/2000/svg"><title>步骤</title></svg>\n'.encode("utf-8"),
        "图片/无关.svg": b'<svg xmlns="http://www.w3.org/2000/svg"/>\n',
        "附件/原件.bin": b"\x00\xff\x01\x80",
    }
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return root


def test_bundle_preserves_selected_documents_actual_images_and_source_bytes(
    bundle_root: Path, tmp_path: Path
) -> None:
    documents = {"入口.md", "章节/嵌套/指南.md"}
    images = {"图片/流程 图.svg", "图片/百分比%.svg", "图片/步骤(1).svg"}
    original = {
        path.relative_to(bundle_root).as_posix(): path.read_bytes()
        for path in bundle_root.rglob("*")
        if path.is_file()
    }

    plan = inspect_bundle([bundle_root / name for name in sorted(documents)], root=bundle_root)

    assert plan.complete and not plan.missing and not plan.rejected
    assert {document.path for document in plan.documents} == documents
    assert {image.path for image in plan.images} == images
    assert len(plan.images) == len(images)
    assert not any("流程" in unquote(reference.target) for reference in plan.omitted_links)
    assert {"章节/不选择.md", "附件/原件.bin"} <= {
        unquote(reference.target) for reference in plan.omitted_links
    }
    output = bundle_root / "新离线包.zip"
    assert write_bundle(plan, output) == output
    assert _read_archive(output) == {name: original[name] for name in documents | images}
    _assert_extracted_images(output, tmp_path / "解压后的资料", documents)
    assert all((bundle_root / name).read_bytes() == content for name, content in original.items())


@pytest.mark.parametrize("relative_root", [False, True], ids=["绝对根目录", "相对根目录"])
def test_relative_sources_are_resolved_against_explicit_root_not_working_directory(
    bundle_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, relative_root: bool
) -> None:
    working_directory = tmp_path / "其他工作目录"
    working_directory.mkdir()
    (working_directory / "入口.md").write_text(
        "# 不是选定文档\n\n![不能读取](工作目录不存在.svg)\n", encoding="utf-8"
    )
    monkeypatch.chdir(working_directory)
    root = Path("..") / bundle_root.name if relative_root else bundle_root
    documents = {"入口.md", "章节/嵌套/指南.md"}

    plan = inspect_bundle([Path(name) for name in sorted(documents)], root=root)

    assert plan.complete and not plan.missing and not plan.rejected
    assert {document.path for document in plan.documents} == documents
    assert {document.path: document.data for document in plan.documents} == {
        name: (bundle_root / name).read_bytes() for name in documents
    }
    assert {image.path for image in plan.images} == {
        "图片/流程 图.svg", "图片/百分比%.svg", "图片/步骤(1).svg"
    }


def test_only_actual_image_tokens_are_collected(bundle_root: Path) -> None:
    source = bundle_root / "令牌边界.md"
    source.write_text(
        "# 只识别实际图片\n\n"
        "`![行内代码](不存在-行内.svg)`\n\n"
        "```markdown\n![围栏代码](不存在-围栏.svg)\n```\n\n"
        "    ![缩进代码](不存在-缩进.svg)\n\n"
        "[未使用定义]: 不存在-未使用.svg\n\n"
        "[普通图片链接](图片/无关.svg)\n\n"
        "\\![转义感叹号](不存在-转义.svg)\n\n"
        "[未选文档](章节/不选择.md)\n",
        encoding="utf-8",
    )

    plan = inspect_bundle([source], root=bundle_root)

    assert plan.complete and not plan.images and not plan.missing and not plan.rejected
    assert {unquote(reference.target) for reference in plan.omitted_links} == {
        "图片/无关.svg",
        "不存在-转义.svg",
        "章节/不选择.md",
    }


def test_image_syntax_inside_an_image_alt_is_not_a_reference(bundle_root: Path, tmp_path: Path) -> None:
    source = bundle_root / "图片替代文本.md"
    secret = bundle_root / "秘密.env"
    secret.write_bytes("不得归档的根内文件".encode("utf-8"))
    source.write_text(
        "# 图片替代文本\n\n![外层图片 ![内层图片](秘密.env)](图片/流程%20图.svg)\n",
        encoding="utf-8",
    )

    plan = inspect_bundle([source], root=bundle_root)

    assert plan.complete and not plan.missing and not plan.rejected
    assert {image.path for image in plan.images} == {"图片/流程 图.svg"}
    assert all("秘密.env" not in unquote(reference.target) for reference in plan.omitted_links)
    output = tmp_path / "替代文本包.zip"
    write_bundle(plan, output)
    assert set(_read_archive(output)) == {source.name, "图片/流程 图.svg"}


@pytest.mark.parametrize("raw_tag", ["script", "style"], ids=["脚本原始文本", "样式原始文本"])
def test_html_img_text_inside_raw_text_elements_is_not_a_reference(
    bundle_root: Path, tmp_path: Path, raw_tag: str
) -> None:
    source = bundle_root / f"{raw_tag}原始文本.md"
    (bundle_root / "秘密.env").write_bytes("不得归档的根内文件".encode("utf-8"))
    raw_text = (
        "const 模板 = '<img src=\"秘密.env\">';"
        if raw_tag == "script"
        else ".模板::after { content: '<img src=\"秘密.env\">'; }"
    )
    source.write_text(
        f"# HTML 原始文本\n\n<{raw_tag}>{raw_text}</{raw_tag}>\n\n"
        '<img src="图片/流程%20图.svg" alt="真实图片">\n',
        encoding="utf-8",
    )

    plan = inspect_bundle([source], root=bundle_root)

    assert plan.complete and not plan.missing and not plan.rejected
    assert {image.path for image in plan.images} == {"图片/流程 图.svg"}
    assert all("秘密.env" not in unquote(reference.target) for reference in plan.omitted_links)
    output = tmp_path / f"{raw_tag}原始文本包.zip"
    write_bundle(plan, output)
    assert set(_read_archive(output)) == {source.name, "图片/流程 图.svg"}


@pytest.mark.parametrize("raw_tag", ["script", "style"], ids=["脚本原始文本", "样式原始文本"])
@pytest.mark.parametrize("self_closing", [False, True], ids=["普通标签", "自闭合标签"])
def test_markdown_images_inside_raw_text_elements_are_not_references(
    bundle_root: Path, raw_tag: str, self_closing: bool
) -> None:
    source = bundle_root / f"{raw_tag}中的Markdown图片.md"
    (bundle_root / "秘密.env").write_bytes("不得归档的根内文件".encode("utf-8"))
    opening_tag = f"<{raw_tag}{'/' if self_closing else ''}>"
    source.write_text(
        f"# 原始文本中的 Markdown 图片\n\n普通段落 {opening_tag}"
        f"![不是图片](秘密.env) [不是链接](秘密.env)</{raw_tag}> "
        "![真实图片](图片/流程%20图.svg)\n",
        encoding="utf-8",
    )

    plan = inspect_bundle([source], root=bundle_root)

    assert plan.complete and not plan.missing and not plan.rejected
    assert {image.path for image in plan.images} == {"图片/流程 图.svg"}
    assert all("秘密.env" not in unquote(reference.target) for reference in plan.omitted_links)


@pytest.mark.parametrize("raw_tag", ["script", "style"], ids=["脚本自闭合标签", "样式自闭合标签"])
def test_self_closing_raw_text_tags_do_not_expose_following_markup_as_images(
    bundle_root: Path, raw_tag: str
) -> None:
    source = bundle_root / f"{raw_tag}自闭合.md"
    (bundle_root / "秘密.env").write_bytes("不得归档的根内文件".encode("utf-8"))
    source.write_text(
        f"# 自闭合原始文本标签\n\n<{raw_tag}/><img src=\"秘密.env\"></{raw_tag}>\n"
        '<img src="图片/流程%20图.svg" alt="真实图片">\n',
        encoding="utf-8",
    )

    plan = inspect_bundle([source], root=bundle_root)

    assert plan.complete and not plan.missing and not plan.rejected
    assert {image.path for image in plan.images} == {"图片/流程 图.svg"}


def test_duplicate_html_image_sources_use_the_first_browser_attribute(bundle_root: Path) -> None:
    source = bundle_root / "重复图片属性.md"
    source.write_text(
        '<img src="不存在-实际图片.svg" src="图片/流程%20图.svg">\n', encoding="utf-8"
    )

    plan = inspect_bundle([source], root=bundle_root)

    assert not plan.complete and not plan.images
    assert [reference.target for reference in plan.missing] == ["不存在-实际图片.svg"]


@pytest.mark.parametrize("document_order", [False, True], ids=["文档先后顺序一", "文档先后顺序二"])
def test_selected_markdown_referenced_as_image_is_archived_once(
    tmp_path: Path, document_order: bool
) -> None:
    root = tmp_path / "选定资料"
    root.mkdir()
    entry = root / "入口.md"
    selected = root / "章节" / "选定指南.md"
    selected.parent.mkdir()
    entry.write_text("# 入口\n\n![选定文档](章节/选定指南.md)\n", encoding="utf-8")
    selected.write_text("# 选定指南\n", encoding="utf-8")
    sources = [selected, entry] if document_order else [entry, selected]

    plan = inspect_bundle(sources, root=root)

    assert plan.complete and not plan.missing and not plan.rejected and not plan.images
    assert {document.path for document in plan.documents} == {entry.name, "章节/选定指南.md"}
    output = tmp_path / "选定文档包.zip"
    write_bundle(plan, output)
    assert _read_archive(output) == {
        entry.name: entry.read_bytes(),
        "章节/选定指南.md": selected.read_bytes(),
    }


@pytest.mark.parametrize("existing_output", [False, True], ids=["新输出", "保留旧ZIP"])
def test_missing_image_blocks_delivery_without_damaging_old_zip(
    tmp_path: Path, existing_output: bool
) -> None:
    source = tmp_path / "缺图.md"
    source.write_text("# 缺图\n\n![缺失](不存在.svg)\n", encoding="utf-8")
    output = tmp_path / "交付.zip"
    if existing_output:
        with ZipFile(output, "w") as archive:
            archive.writestr("原有.txt", "原有交付")
    original_output = output.read_bytes() if existing_output else None

    plan = inspect_bundle([source], root=tmp_path)

    assert not plan.complete and not plan.rejected
    assert len(plan.missing) == 1
    assert plan.missing[0].source == source.name
    assert unquote(plan.missing[0].target) == "不存在.svg"
    assert plan.missing[0].reason
    with pytest.raises(ValueError):
        write_bundle(plan, output)
    assert output.read_bytes() == original_output if existing_output else not output.exists()


def test_external_resources_are_reported_without_network_access(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse_network(*arguments: object, **keywords: object) -> None:
        pytest.fail("离线资源包检查不得尝试访问网络")

    monkeypatch.setattr(socket.socket, "connect", refuse_network)
    monkeypatch.setattr(socket, "getaddrinfo", refuse_network)
    targets = {
        "https://offline.invalid/image.svg",
        "http://offline.invalid/image.svg",
        "//offline.invalid/image.svg",
        "data:image/png;base64,AA==",
        "ftp://offline.invalid/image.svg",
    }
    source = tmp_path / "外部资源.md"
    source.write_text(
        "# 外部资源\n\n"
        + "\n\n".join(f"![未打包图片]({target})" for target in sorted(targets))
        + "\n\n[外部资料](https://offline.invalid/document)\n",
        encoding="utf-8",
    )

    plan = inspect_bundle([source], root=tmp_path)

    assert plan.complete and not plan.images and not plan.missing and not plan.rejected
    assert {reference.target for reference in plan.omitted_links} == targets | {
        "https://offline.invalid/document"
    }
    assert all(reference.source == source.name and reference.reason for reference in plan.omitted_links)
    output = tmp_path / "仅文档.zip"
    write_bundle(plan, output)
    assert _read_archive(output) == {source.name: source.read_bytes()}


@pytest.mark.parametrize(
    "target_kind",
    ["根外相对路径", "编码越界", "绝对路径", "file协议", "根外文件链接", "根外目录链接"],
)
def test_unsafe_local_images_are_rejected(tmp_path: Path, target_kind: str) -> None:
    root = tmp_path / "根目录"
    root.mkdir()
    outside = tmp_path / "机密.svg"
    outside.write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"><title>secret</title></svg>')
    targets = {
        "根外相对路径": "../机密.svg",
        "编码越界": "%2e%2e/%E6%9C%BA%E5%AF%86.svg",
        "绝对路径": str(outside),
        "file协议": outside.as_uri(),
        "根外文件链接": "外部图片.svg",
        "根外目录链接": "外部目录/机密.svg",
    }
    if target_kind == "根外文件链接":
        (root / "外部图片.svg").symlink_to(outside)
    if target_kind == "根外目录链接":
        (root / "外部目录").symlink_to(tmp_path, target_is_directory=True)
    source = root / "危险引用.md"
    source.write_text(f"# 安全边界\n\n![拒绝](<{targets[target_kind]}>)\n", encoding="utf-8")

    plan = inspect_bundle([source], root=root)

    assert not plan.complete and not plan.images and not plan.missing
    assert len(plan.rejected) == 1 and plan.rejected[0].reason
    output = tmp_path / "不应生成.zip"
    with pytest.raises(ValueError):
        write_bundle(plan, output)
    assert not output.exists()


@pytest.mark.parametrize("directory_alias", [False, True], ids=["文件别名", "目录别名"])
def test_internal_symlink_keeps_reference_alias_as_regular_archive_file(
    tmp_path: Path, directory_alias: bool
) -> None:
    root = tmp_path / "资料"
    actual = root / "原图" / "流程.svg"
    actual.parent.mkdir(parents=True)
    actual.write_text('<svg xmlns="http://www.w3.org/2000/svg"><title>原图</title></svg>', encoding="utf-8")
    if directory_alias:
        (root / "别名目录").symlink_to(actual.parent, target_is_directory=True)
        alias = "别名目录/流程.svg"
    else:
        alias = "图片别名.svg"
        (root / alias).symlink_to(actual)
    source = root / "入口.md"
    source.write_text(f"# 别名引用\n\n![流程]({alias})\n", encoding="utf-8")

    plan = inspect_bundle([source], root=root)

    assert plan.complete and {image.path for image in plan.images} == {alias}
    output = tmp_path / "别名包.zip"
    write_bundle(plan, output)
    assert _read_archive(output) == {source.name: source.read_bytes(), alias: actual.read_bytes()}
    _assert_extracted_images(output, tmp_path / "别名解压", {source.name})


def test_write_uses_snapshots_after_sources_become_external_symlinks(tmp_path: Path) -> None:
    root = tmp_path / "资料"
    root.mkdir()
    source = root / "入口.md"
    source.write_text("# 原始文档\n\n![原图](原图.svg)\n", encoding="utf-8")
    image = root / "原图.svg"
    image.write_text('<svg xmlns="http://www.w3.org/2000/svg"><title>原图</title></svg>', encoding="utf-8")
    original = {source.name: source.read_bytes(), image.name: image.read_bytes()}
    plan = inspect_bundle([source], root=root)
    for path in (source, image):
        outside = tmp_path / path.name
        outside.write_text("根外机密，禁止打包", encoding="utf-8")
        path.unlink()
        path.symlink_to(outside)

    output = tmp_path / "快照包.zip"
    write_bundle(plan, output)

    assert _read_archive(output) == original


@pytest.mark.parametrize("resource_kind", ["Markdown文档", "引用图片"], ids=["文档快照", "图片快照"])
@pytest.mark.parametrize("replacement_kind", ["文件链接", "目录链接"], ids=["叶文件替换", "中间目录替换"])
def test_inspect_never_reads_external_bytes_after_path_resolution_race(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    resource_kind: str,
    replacement_kind: str,
) -> None:
    root = tmp_path / "资料"
    document_directory = root / "文档"
    image_directory = root / "图片"
    document_directory.mkdir(parents=True)
    image_directory.mkdir()
    source = document_directory / "入口.md"
    image = image_directory / "流程.svg"
    source_bytes = (
        "# 原始文档\n\n![流程](../图片/流程.svg)\n" if resource_kind == "引用图片" else "# 原始文档\n"
    ).encode("utf-8")
    image_bytes = b'<svg xmlns="http://www.w3.org/2000/svg"><title>original</title></svg>'
    secret_bytes = "根外机密，禁止读取或打包".encode("utf-8")
    source.write_bytes(source_bytes)
    image.write_bytes(image_bytes)
    target = source if resource_kind == "Markdown文档" else image
    outside_directory = tmp_path / "根外资料"
    outside_directory.mkdir()
    outside_file = outside_directory / target.name
    outside_file.write_bytes(secret_bytes)
    saved_directory = target.parent.with_name(f"{target.parent.name}-原目录")
    original_resolve = Path.resolve
    replaced = False

    def resolve_and_replace(path: Path, strict: bool = False) -> Path:
        nonlocal replaced
        resolved = original_resolve(path, strict=strict)
        if Path(path) == target and not replaced:
            replaced = True
            if replacement_kind == "文件链接":
                target.unlink()
                target.symlink_to(outside_file)
            else:
                target.parent.rename(saved_directory)
                target.parent.symlink_to(outside_directory, target_is_directory=True)
        return resolved

    monkeypatch.setattr(Path, "resolve", resolve_and_replace)

    try:
        plan = inspect_bundle([source], root=root)
    except (OSError, ValueError):
        plan = None

    assert replaced
    if plan is None:
        return
    assert all(entry.data != secret_bytes for entry in (*plan.documents, *plan.images))
    assert {document.path: document.data for document in plan.documents} == {"文档/入口.md": source_bytes}
    if resource_kind == "引用图片":
        assert not plan.complete or {entry.path: entry.data for entry in plan.images} == {
            "图片/流程.svg": image_bytes
        }
    else:
        assert not plan.images


def test_output_parent_swap_cannot_redirect_replace_into_source_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "资料"
    root.mkdir()
    source = root / "入口.md"
    source_bytes = "# 原始文档\n".encode("utf-8")
    source.write_bytes(source_bytes)
    plan = inspect_bundle([source], root=root)
    output_directory = tmp_path / "交付目录"
    output_directory.mkdir()
    output = output_directory / source.name
    with ZipFile(output, "w") as archive:
        archive.writestr("原有.txt", "原有交付")
    original_output = output.read_bytes()
    moved_directory = tmp_path / "已移动交付目录"
    original_replace = os.replace
    replaced = False

    def swap_parent_then_replace(source_path: object, destination_path: object, *arguments: object, **keywords: object) -> None:
        nonlocal replaced
        if not replaced and Path(destination_path).name == output.name:
            replaced = True
            output_directory.rename(moved_directory)
            output_directory.symlink_to(root, target_is_directory=True)
        original_replace(source_path, destination_path, *arguments, **keywords)

    monkeypatch.setattr(os, "replace", swap_parent_then_replace)

    try:
        write_bundle(plan, output)
    except (OSError, ValueError):
        pass

    assert replaced
    assert output_directory.is_symlink()
    assert output_directory.resolve() == root.resolve()
    assert source.read_bytes() == source_bytes
    moved_output = moved_directory / output.name
    assert moved_output.exists()
    if moved_output.read_bytes() != original_output:
        assert _read_archive(moved_output) == {source.name: source_bytes}
    else:
        assert moved_output.read_bytes() == original_output


@pytest.mark.parametrize("output_kind", ["选定文档", "引用图片", "其他根内文件", "输出链接", "父目录链接"])
def test_output_cannot_overwrite_source_tree_or_follow_symlink(
    bundle_root: Path, tmp_path: Path, output_kind: str
) -> None:
    source = bundle_root / "入口.md"
    plan = inspect_bundle([source], root=bundle_root)
    original = {path: path.read_bytes() for path in bundle_root.rglob("*") if path.is_file()}
    old_output = tmp_path / "原交付.zip"
    with ZipFile(old_output, "w") as archive:
        archive.writestr("原有.txt", "原有交付")
    original_output = old_output.read_bytes()
    outputs = {
        "选定文档": source,
        "引用图片": bundle_root / "图片" / "流程 图.svg",
        "其他根内文件": bundle_root / "附件" / "原件.bin",
    }
    if output_kind == "输出链接":
        output = tmp_path / "交付链接.zip"
        output.symlink_to(old_output)
    elif output_kind == "父目录链接":
        alias = tmp_path / "根目录别名"
        alias.symlink_to(bundle_root, target_is_directory=True)
        output = alias / "附件" / "原件.bin"
    else:
        output = outputs[output_kind]

    with pytest.raises((ValueError, OSError)):
        write_bundle(plan, output)

    assert all(path.read_bytes() == content for path, content in original.items())
    assert old_output.read_bytes() == original_output
    if output_kind == "输出链接":
        assert output.is_symlink()


def test_real_html_images_are_collected_but_code_is_ignored(bundle_root: Path, tmp_path: Path) -> None:
    source = bundle_root / "HTML图片.md"
    source.write_text(
        '# HTML 图片\n\n<img src="图片/流程%20图.svg" alt="真实图片">\n\n'
        '`<img src="不存在-行内.svg">`\n\n'
        '```html\n<img src="不存在-代码.svg">\n```\n',
        encoding="utf-8",
    )

    plan = inspect_bundle([source], root=bundle_root)

    assert plan.complete and {image.path for image in plan.images} == {"图片/流程 图.svg"}
    output = tmp_path / "HTML图片包.zip"
    write_bundle(plan, output)
    assert set(_read_archive(output)) == {source.name, "图片/流程 图.svg"}
    _assert_extracted_images(output, tmp_path / "HTML解压", {source.name})


def test_srcset_cannot_hide_an_incomplete_delivery(bundle_root: Path, tmp_path: Path) -> None:
    source = bundle_root / "响应式图片.md"
    source.write_text(
        '# 响应式图片\n\n<img src="图片/流程%20图.svg" srcset="不存在.svg 2x">\n',
        encoding="utf-8",
    )

    plan = inspect_bundle([source], root=bundle_root)

    assert not plan.complete and (plan.missing or plan.rejected)
    output = tmp_path / "不完整响应式.zip"
    with pytest.raises(ValueError):
        write_bundle(plan, output)
    assert not output.exists()


@pytest.mark.parametrize("relative_sources", [False, True], ids=["绝对文档路径", "根相对文档路径"])
def test_cli_dry_run_and_real_export_accept_multiple_selected_documents(
    bundle_root: Path, tmp_path: Path, relative_sources: bool
) -> None:
    sources = [bundle_root / "入口.md", bundle_root / "章节" / "嵌套" / "指南.md"]
    output = tmp_path / "命令行交付.zip"
    selected_sources = [source.relative_to(bundle_root) for source in sources] if relative_sources else sources
    arguments = [
        *(str(source) for source in selected_sources), "--root", str(bundle_root), "--out", str(output)
    ]

    dry_run = _run_bundle(*arguments, "--dry-run")

    assert dry_run.returncode == 0, dry_run.stdout + dry_run.stderr
    assert not output.exists()
    assert all(source.name in dry_run.stdout for source in sources)
    assert "流程 图.svg" in unquote(dry_run.stdout)
    assert "不选择.md" in unquote(dry_run.stdout)
    result = _run_bundle(*arguments)
    assert result.returncode == 0, result.stdout + result.stderr
    assert set(_read_archive(output)) == {
        "入口.md", "章节/嵌套/指南.md", "图片/流程 图.svg", "图片/百分比%.svg", "图片/步骤(1).svg"
    }


def test_cli_dry_run_and_export_exclude_non_resource_markup_references(tmp_path: Path) -> None:
    root = tmp_path / "组合资料"
    entry = root / "入口.md"
    selected = root / "章节" / "选定指南.md"
    image = root / "图片" / "真实图片.svg"
    secret = root / "秘密.env"
    selected.parent.mkdir(parents=True)
    image.parent.mkdir(parents=True)
    entry.write_text(
        "# 组合回归\n\n"
        "![外层图片 ![内层图片](秘密.env)](图片/真实图片.svg)\n\n"
        "<script>const 模板 = '<img src=\"秘密.env\">';</script>\n\n"
        "<style>.模板::after { content: '<img src=\"秘密.env\">'; }</style>\n\n"
        "![选定指南](章节/选定指南.md)\n",
        encoding="utf-8",
    )
    selected.write_text("# 显式选定的指南\n", encoding="utf-8")
    image.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>\n', encoding="utf-8")
    secret.write_bytes("不得读取或打包的秘密".encode("utf-8"))
    output = tmp_path / "综合交付.zip"
    arguments = [
        str(entry), str(selected), "--root", str(root), "--out", str(output)
    ]

    dry_run = _run_bundle(*arguments, "--dry-run")

    assert dry_run.returncode == 0, dry_run.stdout + dry_run.stderr
    assert "秘密.env" not in unquote(dry_run.stdout + dry_run.stderr)
    assert "检查完成，未生成 ZIP" in dry_run.stdout
    assert not output.exists()

    result = _run_bundle(*arguments)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "秘密.env" not in unquote(result.stdout + result.stderr)
    assert _read_archive(output) == {
        "入口.md": entry.read_bytes(),
        "章节/选定指南.md": selected.read_bytes(),
        "图片/真实图片.svg": image.read_bytes(),
    }


@pytest.mark.parametrize("dry_run", [False, True], ids=["导出失败", "仅检查失败"])
def test_cli_missing_image_returns_two_and_preserves_old_zip(tmp_path: Path, dry_run: bool) -> None:
    source = tmp_path / "缺图.md"
    source.write_text("# 缺图\n\n![缺失](不存在.svg)\n", encoding="utf-8")
    output = tmp_path / "原交付.zip"
    with ZipFile(output, "w") as archive:
        archive.writestr("原有.txt", "原有交付")
    original = output.read_bytes()
    arguments = [str(source), "--root", str(tmp_path), "--out", str(output)]
    if dry_run:
        arguments.append("--dry-run")

    result = _run_bundle(*arguments)

    assert result.returncode == 2, result.stdout + result.stderr
    assert "不存在.svg" in unquote(result.stdout + result.stderr)
    assert output.read_bytes() == original
