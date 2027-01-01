"""SCORM metadata and sequencing adapted from eLearnKit TypeScript (see NOTICE)."""

import math
import posixpath
import re
from collections import Counter
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from collections.abc import Mapping
from xml.etree.ElementTree import Element

from ._xml import external_xml, number, text, xml
from .models import (
    CompletionThreshold, Diagnostic, ModuleMetadata, ParseFailure, ParseResult,
    Scorm12Details, Scorm2004Details, SequencingLevel, invalid,
)


def completion_score(raw: str) -> Decimal | None:
    """Preserve authored scale within the signed 32-bit decimal scale range."""
    text = raw.strip()
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", text):
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    if not -2147483648 <= -value.as_tuple().exponent <= 2147483647:
        return None
    return value.copy_abs() if value.is_zero() else value


_TIMEOUTS = {"exit,message", "exit,no message", "continue,message", "continue,no message"}
_ROLLUP = {"satisfied", "notSatisfied", "completed", "incomplete"}
_NAVIGATION = {"continue", "previous", "exit", "exitAll", "abandon", "abandonAll", "suspendAll"}
_MANIFEST = "imsmanifest.xml"
_DURATION = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?")


def limit_time(value: str) -> str:
    """SCORM limit conditions use only the time part of an ISO period."""
    return re.sub(r"^P(?:\d+Y)?(?:\d+M)?(?:\d+W)?(?:\d+D)?(?=T|$)", "P", value)


def _seconds(value: str) -> float:
    match = _DURATION.fullmatch(value)
    if not match:
        return 0
    days, hours, minutes, seconds = map(float, match.groups("0"))
    total = days * 86400 + hours * 3600 + minutes * 60 + seconds
    return total if math.isfinite(total) else 0


def _boolean(node: Element, name: str, default: bool = False) -> bool:
    value = node.get(name)
    return value.strip() in {"true", "1"} if value is not None else default


def _sequencing(root: Element, sco_count: int) -> SequencingLevel:
    minimal = False
    for rules in root.iter("sequencing"):
        for node in rules:
            a = node.attrib
            if node.tag == "limitConditions":
                if ((number(a.get("attemptLimit")) or 0) > 0 or a.get("beginTimeLimit")
                        or a.get("endTimeLimit") or any(_seconds(limit_time(v)) > 0 for v in a.values())):
                    return "FULL"
            elif node.tag == "controlMode":
                defaults = ("choice", "choiceExit", "useCurrentAttemptObjectiveInfo",
                            "useCurrentAttemptProgressInfo")
                if _boolean(node, "forwardOnly") or not all(_boolean(node, k, True) for k in defaults):
                    return "FULL"
                minimal = True
            elif node.tag == "deliveryControls":
                completion = _boolean(node, "completionSetByContent")
                objective = _boolean(node, "objectiveSetByContent")
                if not _boolean(node, "tracked", True) or completion != objective:
                    return "FULL"
                minimal = True
            elif node.tag == "randomizationControls":
                timing = (a.get("selectionTiming"), a.get("randomizationTiming"))
                if ((number(a.get("selectCount")) or 0) > 0 or _boolean(node, "reorderChildren")
                        or any(value and value != "never" for value in timing)):
                    return "FULL"
            else:
                return "FULL"
    if sco_count > 1:
        return "MULTI"
    return "MINIMAL" if minimal else "NONE"


def _is_sco(resource: Element | None) -> bool:
    return resource is not None and resource.get(
        "scormType", resource.get("scormtype", "")
    ).lower() == "sco"


def _launch(parent: Element, resources: dict[str, Element]) -> str | None:
    # Search each sibling list for direct launches before descending in order.
    items = parent.findall("item")
    for item in items:
        resource = resources.get(item.get("identifierref", ""))
        if resource is not None and (url := resource.get("href", "").strip()):
            return url
    for item in items:
        if url := _launch(item, resources):
            return url
    return None


def _localized(lom: Element | None, field: str) -> str:
    if lom is None:
        return ""
    for entry in lom.findall(f"general/{field}/*"):
        if entry.tag in {"langstring", "string"}:
            return text(entry)
    return ""


def _details12(org: Element) -> Scorm12Details:
    details = Scorm12Details()
    for item in org.iter("item"):
        if not (key := item.get("identifier")):
            continue
        if (score := number(text(item, "masteryscore"))) is not None and 0 <= score <= 100:
            details.mastery_scores[key] = score
        if rule := text(item, "prerequisites"):
            details.prerequisites[key] = rule
        action = text(item, "timelimitaction") or text(item, "timeLimitAction")
        if action in _TIMEOUTS:
            details.time_limit_actions[key] = action
    return details


def measure(raw: str) -> Decimal:
    return Decimal(raw).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def _valid_threshold(node: Element) -> bool:
    try:
        weight = Decimal(node.get("progressWeight", "1"))
        minimum = Decimal(node.get("minProgressMeasure", text(node) or "1"))
        return 0 <= weight <= 1 and -1 <= minimum <= 1
    except InvalidOperation:
        return False


def _details2004(org: Element, level: SequencingLevel, fourth: bool) -> Scorm2004Details:
    details = Scorm2004Details(level)
    for item in org.iter("item"):
        if not (key := item.get("identifier")):
            continue
        if thresholds := item.findall("completionThreshold"):
            node = thresholds[-1]
            weight = number(node.get("progressWeight"))
            body = text(node)
            simple = bool(body) and not {"completedByMeasure", "minProgressMeasure",
                                         "progressWeight"}.intersection(node.attrib)
            fallback = body if simple or not fourth else None
            minimum = measure(node.get("minProgressMeasure", fallback or "1"))
            details.completion_thresholds[key] = CompletionThreshold(
                completed_by_measure=_boolean(node, "completedByMeasure", simple),
                min_progress_measure=float(minimum),
                progress_weight=weight if weight is not None else 1,
            )
        objective = item.find("sequencing/objectives/primaryObjective")
        if objective is not None and (identifier := objective.get("objectiveID")):
            details.primary_objectives[key] = identifier
        actions = item.findall("sequencing/rollupRules/rollupRule/rollupAction")
        if values := [a for action in actions if (a := action.get("action", "")) in _ROLLUP]:
            details.rollup_actions[key] = values
        controls = item.findall("presentation/navigationInterface/hideLMSUI")
        if hidden := [value for node in controls if (value := text(node)) in _NAVIGATION]:
            details.hidden_navigation[key] = hidden
    return details


def _diagnostics(
    root: Element,
    orgs: list[Element],
    resources: list[Element],
    resource_ids: set[str],
    prefix: str,
    invalid_default: bool,
) -> list[Diagnostic]:
    # Validate references across all organizations, including unselected ones.
    errors = [prefix + "_INVALID_DEFAULT_ORG"] if invalid_default else []
    ids = Counter(x.get("identifier") for x in [root, *orgs, *resources] if x.get("identifier"))
    referenced = set()
    for org in orgs:
        for item in org.iter("item"):
            if ref := item.get("identifierref"):
                referenced.add(ref)
                if ref not in resource_ids:
                    errors.append(prefix + "_MISSING_RESOURCE_REF")
    errors.extend("DUPLICATE_IDENTIFIER" for count in ids.values() if count > 1)
    warnings = []
    for resource in resources:
        if resource.get("identifier") not in referenced:
            warnings.append(Diagnostic("ORPHANED_RESOURCE", "WARNING", _MANIFEST))
        if _is_sco(resource) and not resource.get("href", "").strip():
            errors.append(prefix + "_MISSING_LAUNCH_URL")
    return [Diagnostic(code, "ERROR", _MANIFEST) for code in sorted(errors)] + warnings


def _valid_scores(root: Element) -> bool:
    # Java validates every occurrence before retaining the last bound value.
    for properties in root.iter():
        if properties.tag.lower() != "scormenginepackageproperties":
            continue
        for behavior in properties:
            if behavior.tag.lower() != "behavior":
                continue
            values = list(behavior.attrib.items())
            values.extend((child.tag, child.text or "") for child in behavior)
            for name, value in values:
                if (name.lower() == "thresholdscoreforcompletion" and value.strip()
                        and completion_score(value) is None):
                    return False
    return True


def _valid_package_scores(root: Element, files: Mapping[str, str],
                          course_path: str, course_lom: Element | None) -> bool:
    if not _valid_scores(root):
        return False
    checked = set()
    if course_lom is not None and course_path in files:
        checked.add(course_path)
        if not _valid_scores(course_lom):
            return False
    for metadata in root.iter("metadata"):
        for child in metadata:
            if child.tag.lower() != "location":
                continue
            path = posixpath.normpath((child.text or "").strip())
            if (path in checked or path.startswith(("/", "../"))
                    or not path.lower().endswith(".xml") or path not in files):
                continue
            checked.add(path)
            external = external_xml(files[path])
            if external is not None and not _valid_scores(external):
                return False
    return True


def normalize_2004_ids(root: Element) -> None:
    """Collapse whitespace for child lookups and retain the literal manifest ID."""
    for node in root.iter():
        if node is root:
            continue
        for key in ("identifier", "identifierref", "default"):
            if key in node.attrib:
                node.attrib[key] = node.attrib[key].strip()


def scorm_header(source: str) -> tuple[Element, bool, str] | None:
    namespaces: set[str] = set()
    root = xml(source, namespaces)
    if root is None or root.tag != "manifest":
        return None
    version = text(root, "metadata/schemaversion")
    if not version:
        # Organization metadata can identify the edition without supplying course LOM.
        for metadata in root.findall("organizations/organization/metadata"):
            if text(metadata, "schema").upper() == "ADL SCORM":
                candidate = text(metadata, "schemaversion")
                if re.match(r"(1\.2|2004|(?:CAM +)?1\.3)\b", candidate, re.I):
                    version = candidate
                    break
    versions = [text(child) for child in root.findall("metadata/*")
                if child.tag.lower() == "schemaversion"]
    if not version and versions:
        version = "2004" if any(uri.endswith(("adlcp_v1p2", "adlcp_v1p3")) for uri in namespaces) else "1.2"
    legacy = bool(re.match(r"1\.2\b", version))
    second_edition = not version and "http://www.adlnet.org/xsd/adlcp_v1p2" in namespaces
    if not legacy and not second_edition and not re.match(r"(2004|(?:CAM +)?1\.3)\b", version, re.I):
        return None
    return root, legacy, (versions[-1] if versions else "") or version


def parse_scorm(files: Mapping[str, str], validate: bool = True) -> ParseResult:
    header = scorm_header(files[_MANIFEST])
    if header is None:
        return ParseFailure("DETECTION")
    root, legacy, bound = header
    if not legacy and not all(_valid_threshold(n) for n in root.iter("completionThreshold")):
        return ParseFailure("PARSE")
    # Keep the authored course ID in public metadata while normalizing ID lookups.
    manifest_identifier = root.get("identifier", "")
    if not manifest_identifier.strip():
        return ParseFailure("PARSE")
    if not legacy:
        normalize_2004_ids(root)
    prefix = "SCORM12" if legacy else "SCORM2004"
    lom = root.find("metadata/lom")
    location = posixpath.normpath(root.findtext("metadata/location") or "")
    if (not location.startswith(("/", "../")) and location.lower().endswith(".xml")
            and location in files):
        lom = external_xml(files[location])
        if lom is None:
            return ParseFailure("PARSE")

    course_duration = text(lom, "technical/duration/duration")
    if course_duration.startswith("-") and (":" in course_duration or course_duration.startswith(("-P", "-p"))):
        return ParseFailure("PARSE")
    if not _valid_package_scores(root, files, location, lom):
        return ParseFailure("PARSE")

    orgs = root.findall("organizations/organization")
    container = root.find("organizations")
    default = container.get("default") if container is not None else None
    selected = next((o for o in orgs if o.get("identifier") == default), None)
    org = selected if selected is not None else orgs[0] if orgs else None
    if not legacy and default and org is not None and not org.get("identifier"):
        return ParseFailure("PARSE")
    title = text(org, "title") or _localized(lom, "title")
    if not title:
        return invalid(_MANIFEST, prefix + "_MISSING_TITLE")

    resources = root.findall("resources/resource")
    if any(r.get("scormtype", r.get("scormType")) not in (None, "", "asset", "sco")
           for r in resources):
        return ParseFailure("PARSE")
    if legacy:
        for item in root.iter("item"):
            limit = text(item, "maxtimeallowed")
            if _seconds(limit) >= 2**63 or (":" in limit and any(number(v) is None for v in limit.split(":"))):
                return ParseFailure("PARSE")
    by_id = {r.attrib["identifier"]: r for r in resources if r.get("identifier")}
    if org is None or not (launch := _launch(org, by_id)):
        return invalid(_MANIFEST, prefix + "_MISSING_LAUNCH_URL")
    sco_count = sum(_is_sco(r) for r in resources)
    launch_count = sco_count if legacy else sum(
        _is_sco(by_id.get(item.get("identifierref", ""))) for item in org.iter("item")
    )
    edition = "4TH" if "4th" in bound.lower() else "3RD" if "3rd" in bound.lower() else "2ND"
    edition_name = "SCORM_2004" if bound.startswith("1.2") else f"SCORM_2004_{edition}_EDITION"
    return ModuleMetadata(
        module_type="SCORM_12" if legacy else "SCORM_2004",
        edition="SCORM_12" if legacy else edition_name,
        manifest_file=_MANIFEST, identifier=manifest_identifier, title=title,
        description=_localized(lom, "description") or None, launch_url=launch,
        version=root.get("version"), duration_seconds=_seconds(course_duration),
        xapi_enabled="xAPI.js" in files or "sendStatement.js" in files,
        multiple_launchable_units=launch_count > 1,
        diagnostics=_diagnostics(root, orgs, resources, set(by_id), prefix,
                                 bool(default) and selected is None) if validate else [],
        details=_details12(org) if legacy else _details2004(
            org, _sequencing(root, sco_count), edition_name == "SCORM_2004_4TH_EDITION"
        ),
    )
