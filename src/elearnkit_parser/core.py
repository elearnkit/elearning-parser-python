"""Storage-independent format detection adapted from eLearnKit TypeScript (see NOTICE)."""

from collections.abc import Mapping

from ._activities import parse_cmi5, parse_tincan
from ._aicc import parse_aicc
from ._scorm import parse_scorm
from .models import ParseFailure, ParseResult


def parse_package(files: Mapping[str, str]) -> ParseResult:
    """Inspect decoded text keyed by package-relative POSIX paths without performing I/O."""
    if "imsmanifest.xml" in files:
        return parse_scorm(files)
    if "cmi5.xml" in files:
        return parse_cmi5(files["cmi5.xml"])
    if (aicc := parse_aicc(files)) is not None:
        return aicc
    if "tincan.xml" in files:
        return parse_tincan(files["tincan.xml"])
    return ParseFailure("DETECTION")
