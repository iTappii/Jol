#!/usr/bin/env bash
# Regenerates openapi/openapi.json from the FastAPI app and copies it into the Swift
# package, where swift-openapi-generator builds the client at compile time.
#   ./ios/scripts/sync-openapi.sh          # export + copy
#   ./ios/scripts/sync-openapi.sh --check  # fail if the Swift copy is stale (CI)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SRC="$ROOT/openapi/openapi.json"
DST="$ROOT/ios/JoLKit/Sources/JoLNetwork/openapi.json"

if [[ "${1:-}" == "--check" ]]; then
  diff -q "$SRC" "$DST" >/dev/null || { echo "Swift copy of openapi.json is stale: run ios/scripts/sync-openapi.sh"; exit 1; }
  echo "openapi.json in sync"
  exit 0
fi

if [[ "${SKIP_EXPORT:-0}" != "1" ]]; then
  (cd "$ROOT/server" && SCHEDULER_ENABLED=false python -m app.cli export-openapi "$SRC")
fi
cp "$SRC" "$DST"
echo "Copied to $DST"
