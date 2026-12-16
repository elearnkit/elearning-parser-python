#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 1 ]]; then
  echo "Usage: $0 /path/to/elearning-parser-spec" >&2
  exit 2
fi
spec=$(cd "$1" && pwd)
cd "$(dirname "$0")/.."
if [[ -f "$spec/bindings/elements.py" ]]; then
  python3 "$spec/bindings/elements.py" python | diff -u src/elearnkit_parser/_elements.py -
fi
if [[ -f "$spec/bindings/generate.py" ]]; then
  python3 "$spec/bindings/generate.py" python | diff -u src/elearnkit_parser/_bindings.py -
fi
if [[ -f "$spec/runner/capabilities.py" ]]; then
  PYTHONPATH=src python3 "$spec/runner/capabilities.py" python3 scripts/capability_adapter.py
fi
# Older spec revisions predate the storage profile.
if [[ -f "$spec/runner/storage.py" ]]; then
  PYTHONPATH=src python3 "$spec/runner/storage.py" python3 scripts/storage_adapter.py
fi
exec python3 "$spec/runner/run.py" -- ./scripts/parser-adapter.sh
