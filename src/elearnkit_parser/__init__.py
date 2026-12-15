"""Inspect eLearning package metadata and diagnostics in Python."""

from ._full import parse_package_json
from .core import parse_package
from .inputs import (
    parse_bytes,
    parse_bytes_json,
    parse_path,
    parse_path_json,
    parse_zip,
    parse_zip_json,
)
from .models import (
    AiccDetails,
    AiccPrerequisite,
    Cmi5Details,
    CompletionThreshold,
    Diagnostic,
    ModuleMetadata,
    ModuleType,
    ParseFailure,
    ParseResult,
    Scorm12Details,
    Scorm2004Details,
    SequencingLevel,
    TinCanDetails,
)

__all__ = [
    "parse_bytes_json",
    "parse_package_json",
    "parse_path_json",
    "parse_zip_json",
    "parse_bytes",
    "parse_package",
    "parse_path",
    "parse_zip",
    "AiccDetails",
    "AiccPrerequisite",
    "Cmi5Details",
    "CompletionThreshold",
    "Diagnostic",
    "ModuleMetadata",
    "ModuleType",
    "ParseFailure",
    "ParseResult",
    "Scorm12Details",
    "Scorm2004Details",
    "SequencingLevel",
    "TinCanDetails",
]
