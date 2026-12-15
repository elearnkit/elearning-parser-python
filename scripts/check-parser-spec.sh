#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 1 ]]; then
  echo "Usage: $0 /path/to/elearning-parser-spec" >&2
  exit 2
fi
spec=$(cd "$1" && pwd)
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/src"
exec python3 "$spec/runner/run.py" -- python3 scripts/adapter.py
