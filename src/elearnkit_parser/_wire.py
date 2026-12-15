"""Stable compact UTF-8 JSON for the full parse result."""

import json
import math
import re
from decimal import Decimal
from typing import Any


def _escape(value: str) -> str:
    return re.sub(
        r"\\\\|\\u00[0-9a-f]{2}",
        lambda m: m[0][:2] + m[0][2:].upper(),
        json.dumps(value, ensure_ascii=False),
    )


def encode(value: Any) -> str:
    if isinstance(value, dict):
        keys = sorted(value, key=lambda k: k.encode("utf-16-be"))
        return "{" + ",".join(_escape(k) + ":" + encode(value[k]) for k in keys) + "}"
    if isinstance(value, list):
        return "[" + ",".join(map(encode, value)) + "]"
    if isinstance(value, str):
        return _escape(value)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Nonfinite decimal")
        return str(value)
    if (
        isinstance(value, float)
        and math.isfinite(value)
        and value
        and (abs(value) >= 1e7 or abs(value) < 1e-3)
    ):
        mantissa, exponent = format(Decimal(str(value)).normalize(), "E").split("E")
        return mantissa + ("" if "." in mantissa else ".0") + "E" + str(int(exponent))
    return json.dumps(value, allow_nan=False)
