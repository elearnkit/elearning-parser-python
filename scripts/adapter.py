"""Protocol 3 and 4 JSON Lines adapter for eLearnKit parser conformance."""

import json
import sys
from decimal import Decimal
from pathlib import Path

from elearnkit_parser import parse_path, parse_path_json
from elearnkit_parser._wire import encode


def main() -> None:
    for line in sys.stdin.buffer:
        request = json.loads(line)
        if (
            not isinstance(request, dict)
            or set(request) != {"protocol", "path"}
            or request["protocol"] not in (3, 4)
            or not isinstance(request["path"], str)
            or not Path(request["path"]).is_absolute()
        ):
            raise ValueError("Expected an absolute path and protocol 3 or 4")
        if request["protocol"] == 4:
            sys.stdout.buffer.write(parse_path_json(request["path"]).encode("utf-8") + b"\n")
            sys.stdout.buffer.flush()
            continue
        result = parse_path(request["path"])
        summary = result.to_dict()
        # Restore exact decimal weights that the typed float summary cannot retain.
        thresholds = summary.get("details", {}).get("completionThresholds")
        if thresholds:
            full = json.loads(parse_path_json(request["path"]), parse_float=Decimal)
            for name, threshold in thresholds.items():
                threshold["progressWeight"] = full["metadata"]["completionThresholds"][name][
                    "progressWeight"
                ]
        sys.stdout.buffer.write(encode(summary).encode("utf-8") + b"\n")
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
