"""Protocol 3 and 4 JSON Lines adapter for eLearnKit parser conformance."""

import json
import sys
from pathlib import Path

from elearnkit_parser import parse_path, parse_path_json


def main() -> None:
    for line in sys.stdin.buffer:
        request = json.loads(line)
        if (not isinstance(request, dict) or set(request) != {"protocol", "path"}
                or request["protocol"] not in (3, 4) or not isinstance(request["path"], str)
                or not Path(request["path"]).is_absolute()):
            raise ValueError("Expected an absolute path and protocol 3 or 4")
        if request["protocol"] == 4:
            sys.stdout.buffer.write(parse_path_json(request["path"]).encode("utf-8") + b"\n")
            sys.stdout.buffer.flush()
            continue
        result = parse_path(request["path"])
        print(json.dumps(result.to_dict(), allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
