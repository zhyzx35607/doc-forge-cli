#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export TMPDIR="${TMPDIR:-/tmp}"
mkdir -p "$TMPDIR"
export TMPDIR="$(cd "$TMPDIR" && pwd -P)"
artifact_dir="$TMPDIR/doc-forge-heading-rename"
mkdir -p "$artifact_dir"
work_dir="$(mktemp -d "$artifact_dir/work.XXXXXX")"
log_file="$artifact_dir/verification.log"
: > "$log_file"
exec > >(tee "$log_file") 2>&1

finish() {
  status=$?
  trap - EXIT
  printf '完整运行记录：%s\n' "$log_file"
  printf '最终退出码：%s\n' "$status"
  rm -rf "$work_dir"
  exit "$status"
}
trap finish EXIT

if ! command -v uv >/dev/null 2>&1; then
  echo "需要安装 uv，才能在独立临时环境中安装并运行 Doc Forge。" >&2
  exit 2
fi

export UV_CACHE_DIR="${UV_CACHE_DIR:-$TMPDIR/uv-cache}"
export UV_PROJECT_ENVIRONMENT="$work_dir/venv"
printf '项目：%s\n' "$repo_root"
printf '独立环境：%s\n' "$UV_PROJECT_ENVIRONMENT"
printf '临时目录：%s\n' "$work_dir"
printf '\n$ uv sync --project %q --locked\n' "$repo_root"
uv sync --project "$repo_root" --locked

cli="$UV_PROJECT_ENVIRONMENT/bin/doc-forge"
if [[ ! -x "$cli" ]]; then
  echo "独立环境中未找到已安装的 doc-forge 命令。" >&2
  exit 1
fi

printf '\n$ %q rename-heading（通过临时环境中的正式 CLI）\n' "$cli"
PATH="$UV_PROJECT_ENVIRONMENT/bin:$PATH" TMPDIR="$work_dir" \
  python3 "$repo_root/scripts/smoke_rename_heading.py"

printf '\n标题重命名完整实跑验证通过。\n'
