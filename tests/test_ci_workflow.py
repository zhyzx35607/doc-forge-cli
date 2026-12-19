from __future__ import annotations

import os
from pathlib import Path
import subprocess

import yaml


def test_ci_initializes_runner_paths_before_dependency_setup(tmp_path: Path) -> None:
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"
    job = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["test"]
    assert all("${{ runner." not in str(value) for value in job.get("env", {}).values())
    steps = job["steps"]
    initialize_index = next(
        index for index, step in enumerate(steps) if step.get("name") == "初始化 CI 临时目录"
    )
    setup_index = next(
        index for index, step in enumerate(steps)
        if step.get("uses", "").startswith("astral-sh/setup-uv@")
    )
    assert initialize_index < setup_index
    runner_temp = tmp_path / "runner temp"
    environment_file = tmp_path / "github-env"

    subprocess.run(
        ["bash", "--noprofile", "--norc", "-e", "-o", "pipefail", "-c", steps[initialize_index]["run"]],
        env=os.environ | {"RUNNER_TEMP": str(runner_temp), "GITHUB_ENV": str(environment_file)},
        check=True,
    )

    ci_temp = runner_temp / "doc-forge-ci"
    assert ci_temp.is_dir()
    assert dict(line.split("=", 1) for line in environment_file.read_text().splitlines()) == {
        "TMPDIR": str(ci_temp),
        "UV_PROJECT_ENVIRONMENT": str(ci_temp / "venv"),
        "UV_CACHE_DIR": str(ci_temp / "uv-cache"),
        "PIP_CACHE_DIR": str(ci_temp / "pip-cache"),
        "PLAYWRIGHT_BROWSERS_PATH": str(ci_temp / "browsers"),
    }
    assert steps[setup_index]["with"]["cache-local-path"] == "${{ env.UV_CACHE_DIR }}"
