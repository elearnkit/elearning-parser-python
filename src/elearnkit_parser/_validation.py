"""Detailed validation records, preserving traversal order and duplicates."""

from collections import defaultdict
from typing import Any
from xml.etree.ElementTree import Element

from .models import ParseFailure

Issue = dict[str, Any]


def issue(code: str, location: str, message: str, fix: str | None = None) -> Issue:
    return dict(
        code=code,
        location=location,
        message=message,
        suggestedFix=fix,
        severity="WARNING" if code == "ORPHANED_RESOURCE" else "ERROR",
    )


def validation(issues: list[Issue]) -> dict[str, Any]:
    errors = [i for i in issues if i["severity"] == "ERROR"]
    return dict(
        allIssues=issues,
        errors=errors,
        valid=not errors,
        warnings=[i for i in issues if i["severity"] == "WARNING"],
    )


def fatal(result: ParseFailure, base: str) -> dict[str, Any]:
    out: dict[str, Any] = dict(error=result.error, validation=None)
    if not result.diagnostics:
        return out
    d = result.diagnostics[0]
    code = d.code
    title = code.endswith("_TITLE")
    location = d.location
    if code.startswith("SCORM12_"):
        missing = "<title> element" if title else "launch URL in <resource> element"
        message = f"SCORM 1.2 manifest at '{base}' is missing required {missing}"
    elif code.startswith("SCORM2004_"):
        missing = "<title> element" if title else "<launchUrl> in <resource> element"
        message = "SCORM 2004 manifest is missing a required " + missing
    elif code.startswith("AICC_"):
        location = ".crs file"
        missing = "title" if title else "launch URL"
        message = f"AICC module has empty or missing {missing} in course file (expected in [Course_Data] section)"
    else:
        name = "cmi5" if code.startswith("CMI5_") else "TinCan"
        message = (
            name + " module missing required " + ("title" if title else "launch URL") + " field"
        )
    out["validation"] = validation([issue(code, location, message)])
    return out


def scorm_issues(root: Element, legacy: bool) -> list[Issue]:
    prefix = "SCORM12_" if legacy else "SCORM2004_"
    orgs = root.findall("organizations/organization")
    resources = root.findall("resources/resource")
    references = {i.get("identifierref") for org in orgs for i in org.iter("item")}
    identifiers = {r.get("identifier") for r in resources}
    issues = []
    paths: dict[str, list[str]] = defaultdict(list)

    def record(node: Element, path: str) -> None:
        if identifier := node.get("identifier"):
            paths[identifier].append(path)

    record(root, "manifest/@identifier")
    for org in orgs:
        record(org, "organizations/organization[@identifier='%s']" % org.get("identifier"))
    for r in resources:
        record(r, "resources/resource[@identifier='%s']" % r.get("identifier"))
    for identifier, locations in paths.items():
        if len(locations) > 1:
            path = ", ".join(locations)
            issues.append(
                issue(
                    "DUPLICATE_IDENTIFIER",
                    path,
                    f"Identifier '{identifier}' is used {len(locations)} times but must be unique",
                    "Rename duplicate identifiers to be unique. Locations: " + path,
                )
            )
    for r in resources:
        identifier = r.get("identifier")
        if identifier and identifier not in references:
            issues.append(
                issue(
                    "ORPHANED_RESOURCE",
                    f"resources/resource[@identifier='{identifier}']",
                    f"Resource '{identifier}' is not referenced by any item",
                    "Either reference this resource from an item or remove it to reduce package size",
                )
            )
    container = root.find("organizations")
    default = container.get("default") if container is not None else None
    if default and not any(o.get("identifier") == default for o in orgs):
        issues.append(
            issue(
                prefix + "INVALID_DEFAULT_ORG",
                "organizations/@default",
                f"Default organization '{default}' not found",
                "Ensure the default attribute references a valid organization identifier"
                + ("" if legacy else f". Found: '{default}'"),
            )
        )
    for org in orgs:
        for item in org.iter("item"):
            ref = item.get("identifierref")
            if ref and ref not in identifiers:
                path = f"organization[@identifier='{org.get('identifier')}']/item[@identifier='{item.get('identifier')}']/@identifierref"
                issues.append(
                    issue(
                        prefix + "MISSING_RESOURCE_REF",
                        path,
                        f"Item references non-existent resource '{ref}'",
                        "Ensure the identifierref attribute references a valid resource identifier"
                        + ("" if legacy else f". Referenced: '{ref}'"),
                    )
                )
    for r in resources:
        if r.get("scormtype", r.get("scormType")) == "sco" and not r.get("href", "").strip():
            identifier = r.get("identifier")
            issues.append(
                issue(
                    prefix + "MISSING_LAUNCH_URL",
                    f"resource[@identifier='{identifier}']/@href",
                    f"Resource '{identifier}' is missing href attribute (launch URL)",
                    "Add an href attribute pointing to the SCO's launch file",
                )
            )
    if legacy:
        for org in orgs:
            if not any(i.get("identifierref", "").strip() for i in org.iter("item")):
                issues.append(
                    issue(
                        "SCORM12_NO_LAUNCHABLE_RESOURCE",
                        f"organization[@identifier='{org.get('identifier')}']",
                        f"Organization '{org.get('identifier')}' has no launchable resources",
                        "Add at least one item with an identifierref attribute to reference a launchable resource",
                    )
                )
    return issues
