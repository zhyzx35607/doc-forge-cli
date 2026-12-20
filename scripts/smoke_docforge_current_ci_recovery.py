#!/usr/bin/env python3
"""安装刚构建的 wheel，并验证正式 CLI 生成的离线站点。"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import traceback
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def verify_offline_search_report(evidence: Path, environment_path: Path, cli: Path) -> tuple[Path, dict[str, object]]:
    reports = sorted(evidence.glob("doc-forge-offline-search-*/验收报告.json"))
    require(len(reports) == 1, f"预期恰好生成一个离线搜索报告，实际找到 {len(reports)} 个")
    report_path = reports[0]
    try:
        search_report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise AssertionError(f"无法读取离线搜索报告：{report_path}") from error
    require(isinstance(search_report, dict), f"离线搜索报告格式无效：{report_path}")
    require(search_report.get("passed") is True, f"离线搜索报告未通过：{report_path}")

    expected_cli = cli.resolve()
    environment = environment_path.resolve()
    executable = search_report.get("executable")
    require(isinstance(executable, str) and executable, "离线搜索报告没有记录正式 CLI")
    actual_cli = Path(executable).resolve()
    require(
        actual_cli == expected_cli and actual_cli.is_relative_to(environment),
        f"离线搜索没有使用隔离环境中的 CLI：{actual_cli}",
    )

    commands = search_report.get("commands")
    require(isinstance(commands, list) and commands, "离线搜索报告没有记录 CLI 命令")
    for record in commands:
        command = record.get("command") if isinstance(record, dict) else None
        require(
            isinstance(command, list) and command and isinstance(command[0], str),
            "离线搜索报告包含无效的 CLI 命令记录",
        )
        require(
            Path(command[0]).resolve() == expected_cli,
            f"离线搜索命令没有使用隔离环境中的 CLI：{command[0]}",
        )
    return report_path, search_report


def main() -> int:
    temporary_root = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).resolve()
    temporary_root.mkdir(parents=True, exist_ok=True)
    evidence = Path(tempfile.mkdtemp(prefix="doc-forge-current-ci-recovery-", dir=temporary_root))
    distribution = evidence / "distribution"
    environment_path = evidence / "installed-environment"
    log_path = evidence / "verification.log"
    report_path = evidence / "verification.json"
    log_lines: list[str] = []
    report: dict[str, object] = {
        "started_at": datetime.now().astimezone().isoformat(),
        "passed": False,
        "evidence": str(evidence),
        "commands": [],
        "screenshots": [],
    }

    child_environment = os.environ.copy()
    inherited_cache = Path(child_environment.get("UV_CACHE_DIR", evidence / "uv-cache")).resolve()
    child_environment.update(
        TMPDIR=str(evidence),
        UV_CACHE_DIR=str(inherited_cache if inherited_cache.is_relative_to(temporary_root) else evidence / "uv-cache"),
        PIP_CACHE_DIR=str(evidence / "pip-cache"),
        XDG_CACHE_HOME=str(evidence / "cache"),
        PYTHONPYCACHEPREFIX=str(evidence / "pycache"),
    )
    child_environment.pop("PYTHONPATH", None)
    if not child_environment.get("PLAYWRIGHT_BROWSERS_PATH"):
        browser_cache = Path.home() / ".cache" / "ms-playwright"
        if browser_cache.is_dir():
            child_environment["PLAYWRIGHT_BROWSERS_PATH"] = str(browser_cache)

    def run(command: list[str], cwd: Path, environment: dict[str, str]) -> subprocess.CompletedProcess[str]:
        rendered = shlex.join(command)
        print(f"$ {rendered}  (工作目录：{cwd})", flush=True)
        completed = subprocess.run(
            command,
            cwd=cwd,
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        record = {
            "command": command,
            "cwd": str(cwd),
            "exit_code": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
        }
        report["commands"].append(record)
        log_lines.extend(
            [
                f"$ {rendered}",
                f"工作目录：{cwd}",
                f"退出码：{completed.returncode}",
                "标准输出：",
                completed.stdout,
                "标准错误：",
                completed.stderr,
                "",
            ]
        )
        if completed.stdout:
            print(completed.stdout, end="" if completed.stdout.endswith("\n") else "\n", flush=True)
        if completed.stderr:
            print(completed.stderr, end="" if completed.stderr.endswith("\n") else "\n", file=sys.stderr, flush=True)
        require(completed.returncode == 0, f"命令失败（退出码 {completed.returncode}）：{rendered}")
        return completed

    try:
        require(shutil.which("uv") is not None, "找不到 uv；请先安装 uv 并在 PATH 中提供该命令")
        distribution.mkdir()
        run(["uv", "build", "--wheel", "--out-dir", str(distribution)], ROOT, child_environment)
        wheels = sorted(distribution.glob("*.whl"))
        require(len(wheels) == 1, f"预期恰好构建一个 wheel，实际找到 {len(wheels)} 个")
        wheel = wheels[0]
        report["wheel"] = str(wheel)
        report["wheel_sha256"] = hashlib.sha256(wheel.read_bytes()).hexdigest()

        run(["uv", "venv", "--python", sys.executable, str(environment_path)], evidence, child_environment)
        python = environment_path / "bin" / "python"
        cli = environment_path / "bin" / "doc-forge"
        require(python.is_file(), "临时环境未生成 Python 命令")
        run(["uv", "pip", "install", "--python", str(python), str(wheel)], evidence, child_environment)
        require(cli.is_file(), "安装分发包后未生成 doc-forge 命令")

        installed = run(
            [str(python), "-c", "import doc_forge; print(doc_forge.__file__)"], evidence, child_environment
        ).stdout.strip().splitlines()[-1]
        installed_path = Path(installed).resolve()
        require(
            installed_path.is_relative_to(environment_path.resolve()) and not installed_path.is_relative_to(ROOT),
            f"CLI 导入的包不在隔离安装环境中：{installed_path}",
        )
        report["installed_module"] = str(installed_path)
        report["installed_cli"] = str(cli.resolve())

        smoke_environment = child_environment.copy()
        smoke_environment["PATH"] = str(cli.parent) + os.pathsep + smoke_environment.get("PATH", "")
        run(
            [sys.executable, str(ROOT / "scripts" / "smoke_offline_search.py")],
            evidence,
            smoke_environment,
        )
        search_report_path, search_report = verify_offline_search_report(evidence, environment_path, cli)
        report["offline_search_report"] = str(search_report_path)
        report["offline_search_executable"] = search_report["executable"]
        report["screenshots"] = [str(path) for path in sorted(evidence.rglob("*.png"))]
        require(report["screenshots"], "断网浏览器验证没有生成截图")
        report["passed"] = True
    except Exception:
        report["traceback"] = traceback.format_exc()
        log_lines.append(report["traceback"])
        print(report["traceback"], file=sys.stderr)
    finally:
        report["finished_at"] = datetime.now().astimezone().isoformat()
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
        print(f"{'PASS' if report['passed'] else 'FAIL'} 统一复验：{report_path}")
        print(f"完整命令输出：{log_path}")
        for screenshot in report["screenshots"]:
            print(f"浏览器截图：{screenshot}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
