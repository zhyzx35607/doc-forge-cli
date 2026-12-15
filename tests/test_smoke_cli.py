from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "smoke_cli.sh"
STAGES = [
    "uv sync --extra test --locked",
    "uv run --no-sync doc-forge --help",
    "smoke_heading_rename.sh",
    "smoke_offline_html.sh",
]
STUB = """#!/usr/bin/env bash
set -euo pipefail
stage="$(basename "$0")"
if [[ "$stage" == uv ]]; then
  stage="uv $*"
fi
printf '%s\\n' "$stage" >> "$SMOKE_TRACE"
if [[ "$stage" == "${SMOKE_FAIL:-}" ]]; then
  exit 7
fi
printf '%s\\n' "$TMPDIR" "$UV_PROJECT_ENVIRONMENT" "$UV_CACHE_DIR" \\
  "$PLAYWRIGHT_BROWSERS_PATH" "$PWD" > "$SMOKE_ENVIRONMENT"
"""


@pytest.fixture
def smoke_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repository = tmp_path / "repository with spaces"
    scripts = repository / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(SCRIPT, scripts / SCRIPT.name)
    for name in ("smoke_heading_rename.sh", "smoke_offline_html.sh"):
        (scripts / name).write_text(STUB, encoding="utf-8")
    binaries = tmp_path / "bin"
    binaries.mkdir()
    uv = binaries / "uv"
    uv.write_text(STUB, encoding="utf-8")
    uv.chmod(0o755)
    monkeypatch.setenv("PATH", f"{binaries}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("TMPDIR", str(tmp_path / "external-temp"))
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", str(tmp_path / "external-venv"))
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "external-cache"))
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path / "existing-browsers"))
    monkeypatch.setenv("SMOKE_TRACE", str(repository / "trace.txt"))
    monkeypatch.setenv("SMOKE_ENVIRONMENT", str(repository / "environment.txt"))
    monkeypatch.delenv("SMOKE_FAIL", raising=False)
    monkeypatch.chdir(tmp_path)
    return repository


def run_smoke(repository: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(repository / "scripts" / SCRIPT.name)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_smoke_cli_reuses_checks_and_localizes_temporary_files(smoke_repository: Path) -> None:
    result = run_smoke(smoke_repository)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (smoke_repository / "trace.txt").read_text(encoding="utf-8").splitlines() == STAGES
    assert (smoke_repository / "environment.txt").read_text(encoding="utf-8").splitlines() == [
        str(smoke_repository.parent / "external-temp"),
        str(smoke_repository.parent / "external-venv"),
        str(smoke_repository.parent / "external-cache"),
        str(smoke_repository.parent / "existing-browsers"),
        str(smoke_repository),
    ]
    assert "CLI 综合冒烟验证通过" in result.stdout


@pytest.mark.parametrize("failed_stage", STAGES)
def test_smoke_cli_stops_and_propagates_failures(
    smoke_repository: Path, monkeypatch: pytest.MonkeyPatch, failed_stage: str
) -> None:
    monkeypatch.setenv("SMOKE_FAIL", failed_stage)

    result = run_smoke(smoke_repository)

    assert result.returncode == 7, result.stdout + result.stderr
    assert (smoke_repository / "trace.txt").read_text(encoding="utf-8").splitlines() == (
        STAGES[: STAGES.index(failed_stage) + 1]
    )
    assert "CLI 综合冒烟验证通过" not in result.stdout
