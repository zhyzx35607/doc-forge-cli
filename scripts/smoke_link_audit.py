"""Smoke-test the link-audit CLI against temporary Markdown files."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run_audit(documents: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "doc_forge", "link-audit", str(documents)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="doc-forge-link-audit-") as temporary:
        documents = Path(temporary)
        (documents / "guide.md").write_text("# Guide\n\n## Install\n", encoding="utf-8")
        (documents / "index.md").write_text(
            "# Link Audit\n\n"
            "[有效文件](guide.md)\n"
            "[有效锚点](guide.md#install)\n"
            "[失效文件](missing.md)\n"
            "[失效锚点](guide.md#missing-section)\n",
            encoding="utf-8",
        )

        result = _run_audit(documents)
        if result.returncode != 1:
            raise RuntimeError(
                f"包含失效链接的检查应返回 1，实际为 {result.returncode}：\n"
                f"{result.stdout}{result.stderr}"
            )
        expected = (
            "链接检查完成，发现 2 个失效链接。\n"
            "index.md:5  失效文件 → missing.md  目标文件不存在\n"
            "index.md:6  失效锚点 → guide.md#missing-section  标题锚点不存在\n"
        )
        if result.stdout != expected or "有效文件" in result.stdout or "有效锚点" in result.stdout:
            raise RuntimeError(f"失效链接定位或中文输出不符合预期：\n{result.stdout}{result.stderr}")

        (documents / "missing.md").write_text("# Missing\n", encoding="utf-8")
        (documents / "index.md").write_text(
            "# Link Audit\n\n"
            "[有效文件](guide.md)\n"
            "[有效锚点](guide.md#install)\n"
            "[修复文件](missing.md)\n"
            "[修复锚点](guide.md#install)\n",
            encoding="utf-8",
        )
        repaired = _run_audit(documents)
        if repaired.returncode != 0 or repaired.stdout != "链接检查完成，未发现失效链接。\n":
            raise RuntimeError(f"修复后的链接检查未通过：\n{repaired.stdout}{repaired.stderr}")

    print("PASS link-audit 已定位文件与锚点失效项，且修复复查通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
