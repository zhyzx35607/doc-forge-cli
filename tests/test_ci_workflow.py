from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import subprocess

import yaml


def test_ci_replay_records_runner_and_workspace_artifacts(tmp_path: Path) -> None:
    replay_path = (
        Path(__file__).resolve().parents[1]
        / "docs/evidence/printable-manual-round3/replay_ci.py"
    )
    spec = importlib.util.spec_from_file_location("printable_manual_replay", replay_path)
    assert spec is not None and spec.loader is not None
    replay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(replay)

    workspace = tmp_path / "workspace"
    runner_temp = tmp_path / "runner"
    assert replay.artifact_path_record(
        runner_temp / "doc-forge-ci" / "verification.log", runner_temp, workspace,
    ) == {"root": "runner.temp", "path": "doc-forge-ci/verification.log"}
    assert replay.artifact_path_record(
        workspace / ".artifacts" / "offline-html-bundle" / "verification.log",
        runner_temp,
        workspace,
    ) == {"root": "github.workspace", "path": ".artifacts/offline-html-bundle/verification.log"}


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


def test_ci_preserves_linked_markdown_handbook_evidence() -> None:
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"
    steps = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["test"]["steps"]
    smoke_step = next(step for step in steps if step.get("name") == "检查中文互链离线手册")
    assert smoke_step["shell"] == "bash"
    assert "set -o pipefail" in smoke_step["run"]
    assert (
        'uv run python scripts/smoke_linked_markdown_handbook.py '
        '--output-dir "$TMPDIR/linked-markdown-handbook"'
    ) in smoke_step["run"]
    assert 'tee "$TMPDIR/linked-markdown-handbook.log"' in smoke_step["run"]

    upload_step = next(
        step for step in steps if step.get("name") == "上传中文互链离线手册完整验证记录"
    )
    assert upload_step["if"] == "${{ always() }}"
    assert upload_step["uses"] == "actions/upload-artifact@v4"
    assert upload_step["with"]["path"].splitlines() == [
        "${{ runner.temp }}/doc-forge-ci/linked-markdown-handbook.log",
        "${{ runner.temp }}/doc-forge-ci/linked-markdown-handbook/",
    ]
    assert upload_step["with"]["include-hidden-files"] is True
    assert upload_step["with"]["if-no-files-found"] == "error"


def test_ci_preserves_offline_handbook_search_evidence() -> None:
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"
    steps = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["test"]["steps"]
    linked_handbook_index = next(
        index for index, step in enumerate(steps) if step.get("name") == "检查中文互链离线手册"
    )
    smoke_index = next(
        index for index, step in enumerate(steps)
        if step.get("name") == "检查离线手册全文搜索与跳转"
    )
    code_copy_index = next(
        index for index, step in enumerate(steps)
        if step.get("name") == "检查离线手册代码复制与剪贴板降级"
    )
    assert code_copy_index == linked_handbook_index + 1
    assert smoke_index == code_copy_index + 1
    smoke_step = steps[smoke_index]
    assert smoke_step["shell"] == "bash"
    assert "set -o pipefail" in smoke_step["run"]
    assert (
        'uv run python scripts/smoke_offline_handbook_search.py '
        '--output-dir "$TMPDIR/offline-handbook-search"'
    ) in smoke_step["run"]
    assert 'tee "$TMPDIR/offline-handbook-search.log"' in smoke_step["run"]

    upload_step = next(
        step for step in steps if step.get("name") == "上传离线手册搜索完整验证记录"
    )
    assert upload_step["if"] == "${{ always() }}"
    assert upload_step["uses"] == "actions/upload-artifact@v4"
    assert upload_step["with"]["path"].splitlines() == [
        "${{ runner.temp }}/doc-forge-ci/offline-handbook-search.log",
        "${{ runner.temp }}/doc-forge-ci/offline-handbook-search/",
    ]
    assert upload_step["with"]["include-hidden-files"] is True
    assert upload_step["with"]["if-no-files-found"] == "error"


def test_ci_preserves_offline_handbook_code_copy_evidence() -> None:
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"
    steps = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["test"]["steps"]
    linked_handbook_index = next(
        index for index, step in enumerate(steps) if step.get("name") == "检查中文互链离线手册"
    )
    smoke_index = next(
        index for index, step in enumerate(steps)
        if step.get("name") == "检查离线手册代码复制与剪贴板降级"
    )
    assert smoke_index == linked_handbook_index + 1
    smoke_step = steps[smoke_index]
    assert smoke_step["shell"] == "bash"
    assert "set -o pipefail" in smoke_step["run"]
    assert (
        'uv run python scripts/smoke_offline_handbook_code_copy.py '
        '2>&1 | tee "$TMPDIR/offline-handbook-code-copy.log"'
    ) in smoke_step["run"]

    upload_step = next(
        step for step in steps if step.get("name") == "上传离线手册代码复制完整验证记录"
    )
    assert upload_step["if"] == "${{ always() }}"
    assert upload_step["uses"] == "actions/upload-artifact@v4"
    assert upload_step["with"]["path"].splitlines() == [
        "${{ runner.temp }}/doc-forge-ci/offline-handbook-code-copy.log",
        "${{ runner.temp }}/doc-forge-ci/doc-forge-offline-handbook-code-copy-*/",
    ]
    assert upload_step["with"]["include-hidden-files"] is True
    assert upload_step["with"]["if-no-files-found"] == "error"


def test_ci_preserves_handbook_link_proofreading_evidence() -> None:
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"
    steps = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["test"]["steps"]
    assert any(
        "uv run python scripts/smoke_local_link_check.py" in step.get("run", "")
        for step in steps
    )
    smoke_step = next(
        step for step in steps if step.get("name") == "检查手册链接校对与原始 URL"
    )
    assert smoke_step["shell"] == "bash"
    assert "set -o pipefail" in smoke_step["run"]
    assert (
        'uv run python scripts/smoke_handbook_link_proofreading.py '
        '2>&1 | tee "$TMPDIR/handbook-link-proofreading.log"'
    ) in smoke_step["run"]

    upload_step = next(
        step for step in steps if step.get("name") == "上传手册链接校对完整验证记录"
    )
    assert upload_step["if"] == "${{ always() }}"
    assert upload_step["uses"] == "actions/upload-artifact@v4"
    assert upload_step["with"]["path"] == (
        "${{ runner.temp }}/doc-forge-ci/handbook-link-proofreading.log"
    )
    assert upload_step["with"]["include-hidden-files"] is True
    assert upload_step["with"]["if-no-files-found"] == "error"
