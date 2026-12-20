"""Exercise the link-audit CLI with temporary Markdown files."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

SUCCESS_SUMMARY = "链接检查完成，未发现失效链接。\n"


def _find_cli() -> list[str]:
    executable = shutil.which("doc-forge")
    if executable is not None:
        return [executable]

    executable_name = "doc-forge.exe" if sys.platform == "win32" else "doc-forge"
    bin_directory = "Scripts" if sys.platform == "win32" else "bin"
    project_root = Path(__file__).resolve().parents[1]
    candidates = [Path(sysconfig.get_path("scripts")) / executable_name]
    configured_environment = os.environ.get("UV_PROJECT_ENVIRONMENT")
    if configured_environment:
        project_environment = Path(configured_environment)
        if not project_environment.is_absolute():
            project_environment = project_root / project_environment
        candidates.append(project_environment / bin_directory / executable_name)
    candidates.append(project_root / ".venv" / bin_directory / executable_name)

    for candidate in candidates:
        if candidate.is_file() and (sys.platform == "win32" or os.access(candidate, os.X_OK)):
            return [str(candidate)]
    return [sys.executable, "-m", "doc_forge"]


def _snapshot(documents: Path) -> dict[Path, bytes]:
    return {
        path.relative_to(documents): path.read_bytes()
        for path in documents.rglob("*.md")
    }


def _run_audit(cli: list[str], source: Path, expected_exit: int) -> subprocess.CompletedProcess[str]:
    command = [*cli, "link-audit", str(source)]
    environment = os.environ.copy()
    project_root = str(Path(__file__).resolve().parents[1])
    existing_pythonpath = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = (
        project_root
        if not existing_pythonpath
        else os.pathsep.join((project_root, existing_pythonpath))
    )
    result = subprocess.run(
        command,
        cwd=source.parent,
        env=environment,
        capture_output=True,
        encoding="utf-8",
        text=True,
        check=False,
    )
    print(f"$ {shlex.join(command)}")
    output = result.stdout + result.stderr
    if output:
        print(output, end="" if output.endswith("\n") else "\n")
    print(f"退出状态：{result.returncode}")
    if result.returncode != expected_exit:
        raise RuntimeError(
            f"链接检查应返回退出码 {expected_exit}，实际为 {result.returncode}：\n{output}"
        )
    return result


def _require_unchanged(documents: Path, before: dict[Path, bytes]) -> None:
    after = _snapshot(documents)
    if after != before:
        raise RuntimeError("链接检查修改了临时 Markdown 文档")


def main() -> int:
    cli = _find_cli()
    with tempfile.TemporaryDirectory(prefix="doc-forge-link-audit-") as temporary:
        documents = Path(temporary) / "docs"
        documents.mkdir()
        guide = documents / "guide.md"
        index = documents / "index.md"
        guide.write_text("# Guide\n\n## Install\n", encoding="utf-8")
        index.write_text(
            "# Link Audit\n\n"
            "[有效文件](guide.md)\n"
            "[有效锚点](guide.md#install)\n"
            "[失效文件](missing.md)\n"
            "[失效锚点](guide.md#missing-section)\n"
            "[当前页锚点](#link-audit)\n"
            "[外部链接](https://example.invalid/guide)\n",
            encoding="utf-8",
        )

        before = _snapshot(documents)
        valid_file = _run_audit(cli, index, 1)
        if "index.md:5" not in valid_file.stdout or "index.md:6" not in valid_file.stdout:
            raise RuntimeError(f"单篇文件检查没有准确报告失效行号：\n{valid_file.stdout}")
        _require_unchanged(documents, before)
        print("PASS 单篇文件检查报告了两处失效项，且未修改文档")

        invalid_directory = _run_audit(cli, documents, 1)
        expected_report = (
            "链接检查完成，发现 2 个失效链接。\n"
            "index.md:5  失效文件 → missing.md  目标文件不存在\n"
            "index.md:6  失效锚点 → guide.md#missing-section  标题锚点不存在\n"
        )
        if invalid_directory.stdout != expected_report:
            raise RuntimeError(
                f"目录检查结果未准确区分文件与锚点失效项：\n"
                f"{invalid_directory.stdout}{invalid_directory.stderr}"
            )
        _require_unchanged(documents, before)
        print("PASS 目录检查准确报告失效文件、锚点及行号，且未修改文档")

        (documents / "missing.md").write_text("# Missing\n", encoding="utf-8")
        index.write_text(
            "# Link Audit\n\n"
            "[有效文件](guide.md)\n"
            "[有效锚点](guide.md#install)\n"
            "[修复文件](missing.md)\n"
            "[修复锚点](guide.md#install)\n"
            "[当前页锚点](#link-audit)\n"
            "[外部链接](https://example.invalid/guide)\n",
            encoding="utf-8",
        )
        before = _snapshot(documents)
        repaired_directory = _run_audit(cli, documents, 0)
        if repaired_directory.stdout != SUCCESS_SUMMARY:
            raise RuntimeError(f"修复后的有效链接检查结果不符合预期：\n{repaired_directory.stdout}")
        _require_unchanged(documents, before)
        print("PASS 修复后的文件与锚点链接通过检查，且未修改文档")

    print("Markdown 链接审计冒烟验证通过，临时文件已清理。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
