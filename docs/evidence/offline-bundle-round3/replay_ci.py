"""按已提交的 CI 原命令回放，证据写入工作区外且不替代远端检查。"""

import datetime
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


def replay(root, output):
    if output == root or root in output.parents:
        raise ValueError("回放证据必须保存于工作区外。")
    if git_output(root, "status", "--porcelain"):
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
    results = {
        "head": head,
        "workflow": workflow.relative_to(root).as_posix(),
        "workflow_sha256": hashlib.sha256(workflow_bytes).hexdigest(),
        "start_utc": timestamp(),
        "working_tree_before": git_output(root, "status", "--porcelain"),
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
        save()
        print(f"END {index:02d} rc={completed.returncode}", flush=True)
        if completed.returncode:
            print(log_path.read_text(encoding="utf-8")[-12000:], flush=True)
            return completed.returncode

    for artifact in (
        ".tmp/doc-forge-heading-rename/verification.log",
        ".tmp/offline-html-smoke/离线阅读.png",
    ):
        path = root / artifact
        present = path.is_file() and path.stat().st_size > 0
        results["artifacts"].append(
            {
                "path": artifact,
                "nonempty": present,
                "size": path.stat().st_size if present else 0,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest() if present else None,
            }
        )
        save()
        if not present:
            print(f"FAIL ARTIFACT {artifact}", flush=True)
            return 1
        print(f"ARTIFACT {artifact}: {path.stat().st_size} bytes", flush=True)

    results.update(
        end_utc=timestamp(),
        working_tree_after=git_output(root, "status", "--porcelain"),
        head_after=git_output(root, "rev-parse", "HEAD"),
    )
    results["all_passed"] = (
        not results["working_tree_after"]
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
    sys.exit(replay(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()))
