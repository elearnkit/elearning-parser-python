"""Run each operation independently against a decoded package."""
import json
import sys

from elearnkit_parser import detect_module_type, parse_only_json, validate_package_json

for line in sys.stdin:
    files = json.loads(line)
    print(json.dumps([detect_module_type(files), parse_only_json(files), validate_package_json(files)]))
