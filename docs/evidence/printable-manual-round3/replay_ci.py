"""逐字回放 CI 的全部 run 块；不冒充远端 Actions 执行结果。"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import glob
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

import yaml


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def git_output(root: Path, *arguments: str) -> str:
    return subprocess.check_output(["git", *arguments], cwd=root, text=True).strip()


def artifact_path_record(path: Path, runner_temp: Path, root: Path) -> dict[str, str]:
    try:
        return {"root": "runner.temp", "path": path.relative_to(runner_temp).as_posix()}
    except ValueError:
        try:
            return {"root": "github.workspace", "path": path.relative_to(root).as_posix()}
        except ValueError as error:
            raise ValueError(f"工件路径不在 runner.temp 或 github.workspace 中：{path}") from error


def replay(
    root: Path, output: Path, uv_cache: Path | None, browsers: Path | None,
    seed_requirements: Path | None = None, seed_wheelhouse: Path | None = None,
) -> int:
    if output.is_relative_to(root):
        raise ValueError("证据必须写入工作树外。")
    if git_output(root, "status", "--porcelain"):
        raise ValueError("最终回放要求已提交、干净的工作树。")
    workflow = root / ".github/workflows/ci.yml"
    if sorted(workflow.parent.glob("*.yml")) != [workflow]:
        raise ValueError("工作流集合发生变化，请先复核回放范围。")
    workflow_bytes = workflow.read_bytes()
    definition = yaml.safe_load(workflow_bytes)
    if list(definition["jobs"]) != ["test"]:
        raise ValueError("CI 作业集合发生变化，请先复核回放范围。")
    job = definition["jobs"]["test"]
    head = git_output(root, "rev-parse", "HEAD")
    output.mkdir(parents=True, exist_ok=False)
    runner_temp = output / "runner"
    ci_temp = runner_temp / "doc-forge-ci"
    ci_temp.mkdir(parents=True)
    for name, source in (("uv-cache", uv_cache), ("browsers", browsers)):
        if source is not None:
            if not source.is_dir():
                raise ValueError(f"缓存不存在：{source}")
            (ci_temp / name).symlink_to(source, target_is_directory=True)
    environment = os.environ | {
        "GITHUB_WORKSPACE": str(root), "RUNNER_TEMP": str(runner_temp), "CI": "true",
    }
    contexts = {
        "github.workspace": str(root), "runner.temp": str(runner_temp),
        "github.event_name == 'push' && github.sha || github.event.pull_request.head.sha": head,
    }

    def expand(value: object) -> str:
        def replace(match: re.Match) -> str:
            expression = match.group(1).strip()
            if expression.startswith("env."):
                return environment[expression.removeprefix("env.")]
            return contexts[expression]

        return re.sub(r"\$\{\{(.*?)\}\}", replace, str(value))

    environment.update({key: expand(value) for key, value in job.get("env", {}).items()})
    results = {
        "head": head, "start_utc": timestamp(), "workflow": ".github/workflows/ci.yml",
        "workflow_sha256": hashlib.sha256(workflow_bytes).hexdigest(),
        "expected_run_blocks": sum("run" in step for step in job["steps"]),
        "runner_temp": str(runner_temp), "working_tree_before": "",
        "local_cache_inputs": {"uv_cache": str(uv_cache), "browsers": str(browsers)},
        "local_uv_config": environment.get("UV_CONFIG_FILE"),
        "dependency_bootstrap": [],
        "versions": {
            executable: subprocess.check_output([executable, "--version"], text=True).strip()
            for executable in ("python3", "uv")
        },
        "remote_actions_not_executed": [step["uses"] for step in job["steps"] if "uses" in step],
        "steps": [], "artifacts": [], "all_passed": False,
    }

    def save() -> None:
        (output / "results.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )

    save()
    if seed_requirements is not None and seed_wheelhouse is not None:
        results["seed_requirements_sha256"] = hashlib.sha256(seed_requirements.read_bytes()).hexdigest()
        seed_environment = environment | {
            "TMPDIR": str(ci_temp), "UV_CACHE_DIR": str(ci_temp / "uv-cache"),
        }
        commands = [
            ["uv", "venv", "--python", "3.12", str(ci_temp / "venv")],
            [
                "uv", "pip", "install", "--python", str(ci_temp / "venv/bin/python"),
                "--no-index", "--find-links", str(seed_wheelhouse), "--require-hashes",
                "--requirement", str(seed_requirements),
            ],
        ]
        for index, command in enumerate(commands, 1):
            log_path = output / f"bootstrap-{index:02d}.log"
            print(f"BOOTSTRAP {command}", flush=True)
            with log_path.open("w", encoding="utf-8") as log:
                completed = subprocess.run(
                    command, cwd=root, env=seed_environment, stdout=log, stderr=subprocess.STDOUT,
                )
            results["dependency_bootstrap"].append({
                "command": command, "exit_code": completed.returncode, "log": log_path.name,
                "log_sha256": hashlib.sha256(log_path.read_bytes()).hexdigest(),
            })
            save()
            if completed.returncode:
                print(log_path.read_text(encoding="utf-8"), flush=True)
                return completed.returncode
    for index, step in enumerate(job["steps"], 1):
        if "run" not in step:
            continue
        command = step["run"]
        command_file = output / f"{index:02d}.env"
        command_file.touch()
        overrides = {key: expand(value) for key, value in step.get("env", {}).items()}
        step_environment = environment | overrides | {"GITHUB_ENV": str(command_file)}
        record = {
            "workflow_step": index, "name": step.get("name", command.splitlines()[0]),
            "command": command, "step_environment": overrides, "start_utc": timestamp(),
            "log": f"{index:02d}.log",
        }
        print(f"START {index:02d} {record['name']}\n$ {command}", flush=True)
        log_path = output / record["log"]
        with log_path.open("w", encoding="utf-8") as log:
            completed = subprocess.run(
                ["bash", "--noprofile", "--norc", "-e", "-o", "pipefail", "-c", command],
                cwd=root, env=step_environment, stdout=log, stderr=subprocess.STDOUT,
            )
        additions = dict(
            line.split("=", 1) for line in command_file.read_text(encoding="utf-8").splitlines()
        )
        environment.update(additions)
        record.update(
            end_utc=timestamp(), exit_code=completed.returncode, github_env_updates=additions,
            log_sha256=hashlib.sha256(log_path.read_bytes()).hexdigest(),
        )
        results["steps"].append(record)
        save()
        print(f"END {index:02d} rc={completed.returncode}", flush=True)
        if completed.returncode:
            print(log_path.read_text(encoding="utf-8"), flush=True)
            return completed.returncode

    for step in job["steps"]:
        if not step.get("uses", "").startswith("actions/upload-artifact@"):
            continue
        options = step["with"]
        assert step.get("if") in {"always()", "${{ always() }}"}
        assert options["include-hidden-files"] is True
        assert options["if-no-files-found"] == "error"
        files = set()
        for pattern in expand(options["path"]).splitlines():
            for match in glob.glob(pattern, recursive=True, include_hidden=True):
                path = Path(match)
                files.update(path.rglob("*") if path.is_dir() else [path])
        files = sorted(path for path in files if path.is_file() and path.stat().st_size > 0)
        artifact = {
            "name": options["name"], "nonempty": bool(files),
            "files": [
                {
                    **artifact_path_record(path, runner_temp, root), "size": path.stat().st_size,
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
                for path in files
            ],
        }
        results["artifacts"].append(artifact)
        save()
        if not files:
            print(f"FAIL ARTIFACT {artifact['name']}", flush=True)
            return 1
        print(f"PASS ARTIFACT {artifact['name']}: {len(files)} nonempty files", flush=True)

    results.update(
        end_utc=timestamp(), working_tree_after=git_output(root, "status", "--porcelain"),
        head_after=git_output(root, "rev-parse", "HEAD"),
    )
    results["all_passed"] = (
        not results["working_tree_after"] and results["head_after"] == head
        and workflow.read_bytes() == workflow_bytes
        and len(results["steps"]) == results["expected_run_blocks"]
    )
    save()
    if not results["all_passed"]:
        print("FAIL 回放期间的提交、工作流或工作树发生变化。", flush=True)
        return 1
    print(
        f"PASS {len(results['steps'])}/{results['expected_run_blocks']} exact workflow run blocks; "
        f"{len(results['artifacts'])} artifact gates; clean HEAD={head}", flush=True,
    )
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--uv-cache", type=Path)
    parser.add_argument("--browsers", type=Path)
    parser.add_argument("--seed-requirements", type=Path)
    parser.add_argument("--seed-wheelhouse", type=Path)
    arguments = parser.parse_args()
    if (arguments.seed_requirements is None) != (arguments.seed_wheelhouse is None):
        parser.error("--seed-requirements 和 --seed-wheelhouse 必须同时提供。")
    raise SystemExit(replay(
        arguments.workspace.resolve(), arguments.output.resolve(),
        arguments.uv_cache.resolve() if arguments.uv_cache else None,
        arguments.browsers.resolve() if arguments.browsers else None,
        arguments.seed_requirements.resolve() if arguments.seed_requirements else None,
        arguments.seed_wheelhouse.resolve() if arguments.seed_wheelhouse else None,
    ))
