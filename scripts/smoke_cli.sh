#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -z "${TMPDIR:-}" ]]; then
  TMPDIR="$(mktemp -d "${TMPDIR:-/tmp}/doc-forge-cli-smoke.XXXXXX")"
fi
mkdir -p "$TMPDIR"
export TMPDIR="$(cd "$TMPDIR" && pwd -P)"
export UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-$TMPDIR/venv}"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$TMPDIR/uv-cache}"
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}"
cd "$repo_root"

if ! command -v uv >/dev/null 2>&1; then
  echo "需要安装 uv，才能运行 CLI 综合冒烟验证。" >&2
  exit 2
fi

uv sync --extra test --locked
uv run --no-sync doc-forge --help
bash "$repo_root/scripts/smoke_heading_rename.sh"
bash "$repo_root/scripts/smoke_offline_html.sh"

printf '\nCLI 综合冒烟验证通过。\n'
printf '标题重命名记录：%s/doc-forge-heading-rename/verification.log\n' "$TMPDIR"
printf '离线阅读截图：%s/offline-html-smoke/离线阅读.png\n' "$TMPDIR"
