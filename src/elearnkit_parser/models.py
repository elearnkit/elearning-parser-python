"""Public result types and the protocol 3 JSON projection."""

from dataclasses import asdict, dataclass, field
from typing import Any, Literal, TypeAlias

#: Format identifier returned by package detection.
ModuleType: TypeAlias = Literal["SCORM_12", "SCORM_2004", "AICC", "CMI5", "XAPI"]
#: Level of SCORM 2004 sequencing found in the manifest.
SequencingLevel: TypeAlias = Literal["NONE", "MINIMAL", "MULTI", "FULL"]


@dataclass(slots=True)
class Diagnostic:
    """One validation finding with its severity and package-relative source."""
    code: str
    severity: Literal["ERROR", "WARNING"]
    location: str


@dataclass(slots=True)
class Scorm12Details:
    """SCORM 1.2 mastery scores, prerequisites and time-limit actions by item."""
    mastery_scores: dict[str, float] = field(default_factory=dict)
    prerequisites: dict[str, str] = field(default_factory=dict)
    time_limit_actions: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class CompletionThreshold:
    """SCORM 2004 progress settings used to determine completion."""
    completed_by_measure: bool
    min_progress_measure: float
    progress_weight: float


@dataclass(slots=True)
class Scorm2004Details:
    """SCORM 2004 completion, sequencing and navigation settings."""
    sequencing_level: SequencingLevel
    completion_thresholds: dict[str, CompletionThreshold] = field(default_factory=dict)
    primary_objectives: dict[str, str] = field(default_factory=dict)
    rollup_actions: dict[str, list[str]] = field(default_factory=dict)
    hidden_navigation: dict[str, list[str]] = field(default_factory=dict)


@dataclass(slots=True)
class AiccPrerequisite:
    """Prerequisite expression and optional units for an AICC course unit."""
    unit_id: str
    postfix: list[str]
    optional: list[str]


@dataclass(slots=True)
class AiccDetails:
    """Course unit identifiers and AICC prerequisites."""
    unit_ids: list[str]
    prerequisites: list[AiccPrerequisite]


@dataclass(slots=True)
class Cmi5Details:
    """cmi5 assignable units, move-on rules and context templates."""
    unit_ids: list[str]
    course_context_template: dict[str, object] | None
    move_on: dict[str, str] = field(default_factory=dict)
    mastery_scores: dict[str, float] = field(default_factory=dict)
    unit_context_templates: dict[str, dict[str, object]] = field(default_factory=dict)


@dataclass(slots=True)
class TinCanDetails:
    """xAPI activity identifiers, localized names and launch targets."""
    activity_ids: list[str]
    activity_type: str
    localized_names: dict[str, str]
    localized_launches: dict[str, str] = field(default_factory=dict)
    extensions: dict[str, str] = field(default_factory=dict)


_SPARSE = {
    "time_limit_actions", "primary_objectives", "rollup_actions", "hidden_navigation",
    "localized_launches", "extensions",
}


def _wire_fields(items: list[tuple[str, Any]]) -> dict[str, Any]:
    # asdict calls this only for dataclasses. Preserve course-defined map keys.
    result = {}
    for key, value in items:
        if key in _SPARSE and not value:
            continue
        first, *rest = key.split("_")
        result[first + "".join(word.capitalize() for word in rest)] = value
    return result


@dataclass(slots=True, kw_only=True)
class _Result:
    diagnostics: list[Diagnostic] = field(default_factory=list)

    @property
    def errors(self) -> list[str]:
        """Error codes in the order the diagnostics were recorded."""
        return [d.code for d in self.diagnostics if d.severity == "ERROR"]

    @property
    def warnings(self) -> list[str]:
        """Warning codes in the order the diagnostics were recorded."""
        return [d.code for d in self.diagnostics if d.severity == "WARNING"]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-ready protocol 3 response, including code arrays."""
        result = asdict(self, dict_factory=_wire_fields)
        records = result["diagnostics"]
        records.sort(key=lambda d: (d["severity"], d["code"]))
        result["errors"] = [d["code"] for d in records if d["severity"] == "ERROR"]
        result["warnings"] = [d["code"] for d in records if d["severity"] == "WARNING"]
        return result


@dataclass(slots=True)
class ParseFailure(_Result):
    """No usable metadata could be recovered from the package."""

    error: Literal["DETECTION", "PARSE"]


@dataclass(slots=True, kw_only=True)
class ModuleMetadata(_Result):
    """A parsed course can still have validation errors. Inspect errors before importing."""

    module_type: ModuleType
    edition: str
    manifest_file: str
    identifier: str
    title: str
    description: str | None
    launch_url: str
    details: Scorm12Details | Scorm2004Details | AiccDetails | Cmi5Details | TinCanDetails
    version: str | None = None
    duration_seconds: float = 0
    multiple_launchable_units: bool = False
    xapi_enabled: bool = False


#: Summary result. Check for ParseFailure before reading module metadata.
ParseResult: TypeAlias = ModuleMetadata | ParseFailure


def invalid(location: str, code: str) -> ParseFailure:
    return ParseFailure("PARSE", diagnostics=[Diagnostic(code, "ERROR", location)])
