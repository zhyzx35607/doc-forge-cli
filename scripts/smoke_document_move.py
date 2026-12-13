#!/usr/bin/env python3
"""在临时副本中验证文档迁移、冲突保护和离线链接检查。"""

import shutil
import subprocess
import tempfile
from pathlib import Path


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "document_move"
SOURCE = "草稿/旧稿/快速入门.md"
TARGET = "指南/快速入门.md"
REFERRERS = ("项目首页.md", "交付/发布说明.md", "团队/维护/检查记录.md")


def run(*args: str, expected: int = 0) -> str:
    command = ["doc-forge", *args]
    result = subprocess.run(command, text=True, capture_output=True)
    output = result.stdout + result.stderr
    if result.returncode != expected:
        raise RuntimeError(
            f"{' '.join(command)} 退出码应为 {expected}，实际为 {result.returncode}：\n{output}"
        )
    print(output, end="")
    return output


def snapshot(root: Path) -> dict[str, bytes | None]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    }


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="doc-forge-move-") as work:
        root = shutil.copytree(EXAMPLE, Path(work) / "手册")
        audit = ("link-audit", str(root), "--skip-web")
        move = ("move", SOURCE, TARGET, "--root", str(root))
        run(*audit)
        before = snapshot(root)
        preview = run(*move)
        for path in (SOURCE, TARGET, *REFERRERS):
            if path not in preview:
                raise RuntimeError(f"预览未列出路径：{path}")
        if snapshot(root) != before:
            raise RuntimeError("预览改动了示例文件或目录")

        conflict = run("move", SOURCE, "项目首页.md", "--root", str(root), "--apply", expected=2)
        if "已存在" not in conflict or snapshot(root) != before:
            raise RuntimeError("目标已存在时应提示冲突并保留所有文件和目录")

        run(*move, "--apply")
        if (root / SOURCE).exists() or not (root / TARGET).is_file():
            raise RuntimeError("迁移后的文件位置不正确")
        for path in REFERRERS:
            expected = (EXAMPLE / path).read_bytes().replace(SOURCE.encode(), TARGET.encode())
            if (root / path).read_bytes() != expected:
                raise RuntimeError(f"引用路径或锚点不符合预期：{path}")
        expected = (EXAMPLE / SOURCE).read_bytes().replace(b"](../../", b"](../")
        if (root / TARGET).read_bytes() != expected:
            raise RuntimeError("迁移文档中的图片、链接、锚点或正文不符合预期")
        run(*audit)
        print("文档迁移验证通过：预览和冲突未改动文件，应用前后均无断链。")


if __name__ == "__main__":
    main()
