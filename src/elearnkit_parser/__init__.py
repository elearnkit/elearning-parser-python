"""Inspect eLearning package metadata and diagnostics in Python."""

from .core import parse_package
from .inputs import parse_bytes, parse_path, parse_zip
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
    "parse_bytes", "parse_package", "parse_path", "parse_zip",
    "AiccDetails", "AiccPrerequisite", "Cmi5Details", "CompletionThreshold",
    "Diagnostic", "ModuleMetadata", "ModuleType", "ParseFailure", "ParseResult",
    "Scorm12Details", "Scorm2004Details", "SequencingLevel", "TinCanDetails",
]
