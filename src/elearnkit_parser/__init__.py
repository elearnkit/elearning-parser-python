"""Inspect eLearning package metadata and diagnostics in Python."""

from ._full import parse_package_json, parse_only_json, validate_package_json
from .options import ParserOptions
from .cache import CachedFileAccess
from .registry import DetectionError, DetectorPlugin, ParserRegistry
from .core import parse_package, detect_module_type
from .inputs import (
    FileAccess,
    file_exists_batch,
    full_path,
    parse_access,
    parse_access_json,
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
    "CachedFileAccess",
    "DetectionError",
    "DetectorPlugin",
    "ParserRegistry",
    "ParserOptions",
    "detect_module_type",
    "parse_only_json",
    "validate_package_json",
    "FileAccess",
    "file_exists_batch",
    "full_path",
    "parse_access",
    "parse_access_json",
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
