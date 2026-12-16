from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "smoke_offline_html.sh"
UV_STUB = """#!/usr/bin/env bash
set -euo pipefail
printf '%s\\t%s\\t%s\\n' "$TMPDIR" "$UV_PROJECT_ENVIRONMENT" "$UV_CACHE_DIR" >> "$SMOKE_ENVIRONMENT"
printf '%s\\n' "$*" >> "$SMOKE_TRACE"
if [[ "$*" == *"smoke_offline_html.py"* ]]; then
  mkdir -p "$TMPDIR/offline-html-smoke"
  printf 'png' > "$TMPDIR/offline-html-smoke/离线阅读.png"
fi
"""


@pytest.fixture
def smoke_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    repository = tmp_path / "repository with spaces"
    scripts = repository / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(SCRIPT, scripts / SCRIPT.name)

    binaries = tmp_path / "bin"
    binaries.mkdir()
    uv = binaries / "uv"
    uv.write_text(UV_STUB, encoding="utf-8")
    uv.chmod(0o755)

    temporary = tmp_path / "external temp"
    environment = tmp_path / "external venv"
    cache = tmp_path / "external cache"
    monkeypatch.setenv("PATH", f"{binaries}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("TMPDIR", str(temporary))
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", str(environment))
    monkeypatch.setenv("UV_CACHE_DIR", str(cache))
    monkeypatch.setenv("SMOKE_ENVIRONMENT", str(repository / "environment.txt"))
    monkeypatch.setenv("SMOKE_TRACE", str(repository / "trace.txt"))
    return repository, temporary


def test_offline_smoke_reuses_configured_uv_environment(
    smoke_repository: tuple[Path, Path],
) -> None:
    repository, temporary = smoke_repository
    result = subprocess.run(
        ["bash", str(repository / "scripts" / SCRIPT.name)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert (repository / "environment.txt").read_text(encoding="utf-8").splitlines() == [
        f"{temporary.resolve()}\t{temporary.parent / 'external venv'}\t{temporary.parent / 'external cache'}",
        f"{temporary.resolve()}\t{temporary.parent / 'external venv'}\t{temporary.parent / 'external cache'}",
    ]
    trace = (repository / "trace.txt").read_text(encoding="utf-8").splitlines()
    assert len(trace) == 2
    assert "scripts/smoke_offline_html.py" in trace[0]
    assert "scripts/smoke_clickable_document_toc.py" in trace[1]
    assert f"{temporary.resolve()}/offline-html-smoke/离线阅读.png" in result.stdout


def test_offline_smoke_defaults_uv_paths_under_tmpdir(
    smoke_repository: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    repository, temporary = smoke_repository
    monkeypatch.delenv("UV_PROJECT_ENVIRONMENT")
    monkeypatch.delenv("UV_CACHE_DIR")

    result = subprocess.run(
        ["bash", str(repository / "scripts" / SCRIPT.name)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert (repository / "environment.txt").read_text(encoding="utf-8").splitlines() == [
        f"{temporary.resolve()}\t{temporary.resolve() / 'venv'}\t{temporary.resolve() / 'uv-cache'}",
        f"{temporary.resolve()}\t{temporary.resolve() / 'venv'}\t{temporary.resolve() / 'uv-cache'}",
    ]
    assert f"{temporary.resolve()}/offline-html-smoke/离线阅读.png" in result.stdout
