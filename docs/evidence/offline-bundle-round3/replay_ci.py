"""按已提交的 CI 原命令回放，证据写入工作区外且不替代远端检查。"""

import argparse
import datetime
import glob
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import yaml


def timestamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def git_output(root, *arguments):
    return subprocess.check_output(["git", *arguments], cwd=root, text=True).strip()


def tree_digest(root):
    digest = hashlib.sha256(subprocess.check_output(["git", "diff", "--binary", "HEAD"], cwd=root))
    untracked = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard", "-z"], cwd=root
    ).split(b"\0")
    for name in sorted(filter(None, untracked)):
        path = root / os.fsdecode(name)
        digest.update(name + b"\0")
        digest.update(os.fsencode(os.readlink(path)) if path.is_symlink() else path.read_bytes())
    return digest.hexdigest()


def replay(root, output, allow_dirty=False):
    if output == root or root in output.parents:
        raise ValueError("回放证据必须保存于工作区外。")
    initial_status = git_output(root, "status", "--porcelain")
    initial_digest = tree_digest(root)
    if initial_status and not allow_dirty:
        raise ValueError("只对干净工作树执行最终提交回放。")
    workflow = root / ".github/workflows/ci.yml"
    if sorted(workflow.parent.glob("*.yml")) != [workflow]:
        raise ValueError("工作流集合已变化，需先复核回放范围。")
    workflow_bytes = workflow.read_bytes()
    definition = yaml.safe_load(workflow_bytes)
    if list(definition["jobs"]) != ["test"]:
        raise ValueError("CI 作业集合已变化，需先复核回放范围。")
    job = definition["jobs"]["test"]
    environment = os.environ.copy()
    job_environment = {
        key: str(value).replace("${{ github.workspace }}", str(root))
        for key, value in job.get("env", {}).items()
    }
    environment.update(job_environment)
    head = git_output(root, "rev-parse", "HEAD")
    output.mkdir(parents=True, exist_ok=False)
    runner_temp = output / "runner-temp"
    runner_temp.mkdir()
    environment_file = output / "github.env"
    environment_file.touch()
    environment.update(
        GITHUB_WORKSPACE=str(root), RUNNER_TEMP=str(runner_temp), GITHUB_ENV=str(environment_file)
    )
    results = {
        "head": head,
        "workflow": workflow.relative_to(root).as_posix(),
        "workflow_sha256": hashlib.sha256(workflow_bytes).hexdigest(),
        "start_utc": timestamp(),
        "working_tree_before": initial_status,
        "tree_digest_before": initial_digest,
        "allow_dirty": allow_dirty,
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "runner_temp": str(runner_temp),
        "job_environment": job_environment,
        "expected_run_blocks": sum("run" in step for step in job["steps"]),
        "remote_actions_not_replayed": [
            step["uses"] for step in job["steps"] if "uses" in step
        ],
        "steps": [],
        "artifacts": [],
        "all_passed": False,
    }

    def save():
        (output / "results.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    save()
    for index, step in enumerate(job["steps"], 1):
        if "run" not in step:
            continue
        command = step["run"]
        overrides = step.get("env", {}).copy()
        if "EXPECTED_HEAD_SHA" in overrides:
            overrides["EXPECTED_HEAD_SHA"] = head
        step_environment = environment | {key: str(value) for key, value in overrides.items()}
        record = {
            "workflow_step": index,
            "name": step.get("name", command.splitlines()[0]),
            "command": command,
            "step_environment": overrides,
            "start_utc": timestamp(),
            "log": f"{index:02d}.log",
        }
        print(f"START {index:02d} {record['name']}", flush=True)
        log_path = output / record["log"]
        (output / f"{index:02d}.sh").write_text(command, encoding="utf-8")
        with log_path.open("w", encoding="utf-8") as log:
            completed = subprocess.run(
                ["bash", "--noprofile", "--norc", "-e", "-o", "pipefail", "-c", command],
                cwd=root,
                env=step_environment,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        record.update(
            end_utc=timestamp(),
            exit_code=completed.returncode,
            log_sha256=hashlib.sha256(log_path.read_bytes()).hexdigest(),
        )
        results["steps"].append(record)
        (output / f"{index:02d}.exit-code").write_text(f"{completed.returncode}\n", encoding="utf-8")
        for line in environment_file.read_text(encoding="utf-8").splitlines():
            key, separator, value = line.partition("=")
            if not separator or not key.isidentifier():
                raise ValueError(f"当前回放器不支持此 GITHUB_ENV 格式：{line!r}")
            environment[key] = value
        save()
        print(f"END {index:02d} rc={completed.returncode}", flush=True)
        if completed.returncode:
            print(log_path.read_text(encoding="utf-8")[-12000:], flush=True)
            return completed.returncode

    for step in job["steps"]:
        if not step.get("uses", "").startswith("actions/upload-artifact@"):
            continue
        for pattern in step["with"]["path"].splitlines():
            expanded = pattern.replace("${{ runner.temp }}", str(runner_temp)).replace(
                "${{ github.workspace }}", str(root)
            )
            files = set()
            for match in glob.glob(expanded):
                path = Path(match)
                files.update(path.rglob("*") if path.is_dir() else [path])
            files = sorted(path for path in files if path.is_file())
            record = {
                "name": step.get("name"), "pattern": pattern,
                "files": [
                    {
                        "path": str(path.relative_to(runner_temp)), "size": path.stat().st_size,
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    }
                    for path in files
                ],
                "present": bool(files),
            }
            results["artifacts"].append(record)
            save()
            if not files:
                print(f"FAIL ARTIFACT {pattern}", flush=True)
                return 1
            print(f"ARTIFACT {pattern}: {len(files)} files", flush=True)

    results.update(
        end_utc=timestamp(),
        working_tree_after=git_output(root, "status", "--porcelain"),
        head_after=git_output(root, "rev-parse", "HEAD"),
        tree_digest_after=tree_digest(root),
    )
    results["all_passed"] = (
        results["working_tree_after"] == initial_status
        and results["tree_digest_after"] == initial_digest
        and results["head_after"] == head
        and workflow.read_bytes() == workflow_bytes
        and len(results["steps"]) == results["expected_run_blocks"]
    )
    save()
    if not results["all_passed"]:
        print("FAIL 回放期间的提交、工作流或工作树发生变化。", flush=True)
        return 1
    print(f"PASS {len(results['steps'])} workflow run blocks; HEAD={head}", flush=True)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--allow-dirty", action="store_true", help="允许提交前回放，但工作树必须全程不变。")
    arguments = parser.parse_args()
    sys.exit(replay(arguments.root.resolve(), arguments.output.resolve(), arguments.allow_dirty))
