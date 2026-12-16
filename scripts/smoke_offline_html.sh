#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export TMPDIR="${TMPDIR:-/tmp}"
mkdir -p "$TMPDIR"
export TMPDIR="$(cd "$TMPDIR" && pwd -P)"
export UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-$TMPDIR/venv}"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$TMPDIR/uv-cache}"

cd "$repo_root"
uv run --no-sync python "$repo_root/scripts/smoke_offline_html.py"

screenshot="$TMPDIR/offline-html-smoke/离线阅读.png"
if [[ ! -s "$screenshot" ]]; then
  echo "离线阅读截图未生成或为空：$screenshot" >&2
  exit 1
fi
printf '离线阅读截图：%s\n' "$screenshot"

uv run --no-sync python "$repo_root/scripts/smoke_clickable_document_toc.py"
printf '目录与章节链接记录：%s/toc-smoke/章节链接验证.json\n' "$TMPDIR"
