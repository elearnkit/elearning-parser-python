"""cmi5 and Tin Can metadata adapted from eLearnKit TypeScript (see NOTICE)."""

from collections.abc import Iterator
from xml.etree.ElementTree import Element

from ._xml import number, text, xml
from .models import Cmi5Details, ModuleMetadata, ParseFailure, ParseResult, TinCanDetails, invalid


_CRITERIA = {
    "Passed": "PASSED", "Completed": "COMPLETED", "NotApplicable": "NOT_APPLICABLE",
    "CompletedAndPassed": "COMPLETED_AND_PASSED", "CompletedOrPassed": "COMPLETED_OR_PASSED",
}


def _context(node: Element) -> dict[str, object]:
    return {item.tag: _context(item) if len(item) else text(item) for item in node}


def _units(container: Element) -> Iterator[Element]:
    for child in container:
        if child.tag == "au":
            yield child
        elif child.tag == "block":
            yield from _units(child)


def parse_cmi5(source: str) -> ParseResult:
    root = xml(source)
    if root is None or root.tag != "courseStructure" or (course := root.find("course")) is None:
        return ParseFailure("PARSE")
    title = text(course, "title/langstring")
    if not title:
        return invalid("cmi5.xml", "CMI5_MISSING_TITLE")
    units = list(_units(root))
    if not units or not (url := text(units[0], "url")):
        return invalid("cmi5.xml", "CMI5_MISSING_LAUNCH_URL")
    if not course.get("id", "").strip():
        return ParseFailure("PARSE")
    template = course.find("contextTemplate")
    details = Cmi5Details([], _context(template) if template is not None else None)
    for unit in units:
        identifier = unit.get("id", "")
        if not identifier.strip():
            return ParseFailure("PARSE")
        details.unit_ids.append(identifier)
        if move_on := _CRITERIA.get(unit.get("moveOn", "")):
            details.move_on[identifier] = move_on
        score = number(unit.get("masteryScore"))
        if score is not None and 0 <= score <= 1:
            details.mastery_scores[identifier] = score
        if (template := unit.find("contextTemplate")) is not None:
            details.unit_context_templates[identifier] = _context(template)
    return ModuleMetadata(
        module_type="CMI5", edition="CMI5", manifest_file="cmi5.xml",
        identifier=course.get("id", ""), title=title,
        description=text(course, "description/langstring") or None,
        launch_url=url, xapi_enabled=True, details=details,
    )


def _localized(entries: list[Element]) -> dict[str, str]:
    return {node.get("lang", "").strip() or "und": text(node) for node in entries}


def parse_tincan(source: str) -> ParseResult:
    root = xml(source)
    if root is None or root.tag != "tincan" or not (activities := root.findall("activities/activity")):
        return ParseFailure("PARSE")
    first = activities[0]
    if not (title := text(first, "name")):
        return invalid("tincan.xml", "XAPI_MISSING_TITLE")
    if not (url := text(first, "launch")):
        return invalid("tincan.xml", "XAPI_MISSING_LAUNCH_URL")
    if not first.get("type", "").strip() or any(not a.get("id", "").strip() for a in activities):
        return ParseFailure("PARSE")
    launches = first.findall("launch")
    details = TinCanDetails(
        activity_ids=[item.get("id", "") for item in activities],
        activity_type=first.get("type", ""),
        localized_names=_localized(first.findall("name")),
        localized_launches=_localized(launches) if len(launches) > 1 else {},
    )
    ns = {"elk": "https://elearnkit.dev/ns/tincan"}
    for entry in first.findall("elk:extensions/elk:extension", ns):
        if key := entry.get("key", "").strip():
            details.extensions[key] = text(entry)
    return ModuleMetadata(
        module_type="XAPI", edition="XAPI", manifest_file="tincan.xml",
        identifier=first.get("id", ""), title=title,
        description=text(first, "description") or None,
        launch_url=url, xapi_enabled=True, details=details,
    )
