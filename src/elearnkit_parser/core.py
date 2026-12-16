"""Storage-independent format detection adapted from eLearnKit TypeScript (see NOTICE)."""

from collections.abc import Mapping

from ._activities import parse_cmi5, parse_tincan
from ._aicc import parse_aicc
from ._scorm import parse_scorm, scorm_header
from .options import ParserOptions
from .models import ModuleType, ParseFailure, ParseResult


def detect_module_type(files: Mapping[str, str]) -> ModuleType | None:
    """Identify the format without loading related documents or validating the course."""
    if "imsmanifest.xml" in files:
        header = scorm_header(files["imsmanifest.xml"])
        return ("SCORM_12" if header[1] else "SCORM_2004") if header else None
    if "cmi5.xml" in files:
        return "CMI5"
    names = [p.lower() for p in files if "/" not in p]
    if any(p.endswith(".au") for p in names) and any(p.endswith(".crs") for p in names):
        return "AICC"
    return "XAPI" if "tincan.xml" in files else None


def parse_package(files: Mapping[str, str], *, options: ParserOptions = ParserOptions(),
                  validate: bool = True) -> ParseResult:
    """Inspect decoded text keyed by package-relative POSIX paths without performing I/O."""
    def oversized(path: str) -> bool:
        limit = options.max_manifest_size
        return limit is not None and len(files[path].encode()) > limit

    if "imsmanifest.xml" in files:
        if oversized("imsmanifest.xml"):
            return ParseFailure("PARSE")
        return parse_scorm(files, validate)
    if "cmi5.xml" in files:
        if oversized("cmi5.xml"):
            return ParseFailure("PARSE")
        return parse_cmi5(files["cmi5.xml"])
    if (aicc := parse_aicc(files)) is not None:
        return aicc
    if "tincan.xml" in files:
        if oversized("tincan.xml"):
            return ParseFailure("PARSE")
        return parse_tincan(files["tincan.xml"])
    return ParseFailure("DETECTION")
