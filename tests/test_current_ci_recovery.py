from __future__ import annotations

import json
import importlib.util
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "smoke_docforge_current_ci_recovery.py"
SPEC = importlib.util.spec_from_file_location("smoke_docforge_current_ci_recovery", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
verify_offline_search_report = MODULE.verify_offline_search_report


def write_search_report(
    evidence: Path,
    executable: Path,
    commands: list[list[str]] | None = None,
) -> Path:
    report_path = evidence / "doc-forge-offline-search-run" / "验收报告.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text(
        json.dumps(
            {
                "passed": True,
                "executable": str(executable),
                "commands": [
                    {"command": command}
                    for command in commands or [[str(executable), "site", "build"]]
                ],
            }
        ),
        encoding="utf-8",
    )
    return report_path


def test_recovery_report_confirms_installed_cli_and_nested_commands(tmp_path: Path) -> None:
    environment = tmp_path / "installed-environment"
    cli = environment / "bin" / "doc-forge"
    cli.parent.mkdir(parents=True)
    cli.touch()
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    report_path = write_search_report(
        evidence,
        cli,
        [[str(cli), "site", "build"], [str(cli), "site", "bundle"]],
    )

    actual_path, report = verify_offline_search_report(evidence, environment, cli)

    assert actual_path == report_path
    assert report["executable"] == str(cli)


@pytest.mark.parametrize("source", ["report", "command"], ids=["报告路径", "命令路径"])
def test_recovery_report_rejects_source_tree_cli(tmp_path: Path, source: str) -> None:
    environment = tmp_path / "installed-environment"
    cli = environment / "bin" / "doc-forge"
    cli.parent.mkdir(parents=True)
    cli.touch()
    source_cli = tmp_path / "repository" / "doc-forge"
    source_cli.parent.mkdir()
    source_cli.touch()
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    reported_executable = source_cli if source == "report" else cli
    commands = [[str(source_cli if source == "command" else cli), "site", "build"]]
    write_search_report(evidence, reported_executable, commands)

    with pytest.raises(AssertionError, match="隔离环境中的 CLI"):
        verify_offline_search_report(evidence, environment, cli)
