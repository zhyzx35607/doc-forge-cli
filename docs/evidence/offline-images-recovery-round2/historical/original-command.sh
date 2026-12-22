set -o pipefail
mkdir -p "$GITHUB_WORKSPACE/.artifacts/offline-html-bundle"
uv run python scripts/smoke_offline_html_bundle.py --output-dir "$GITHUB_WORKSPACE/.artifacts/offline-html-bundle" 2>&1 | tee "$GITHUB_WORKSPACE/.artifacts/offline-html-bundle/verification.log"
