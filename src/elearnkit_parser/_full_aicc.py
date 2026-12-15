"""AICC course, AU, descriptor and prerequisite serialization."""

import re
from collections.abc import Mapping

from ._aicc import _course, _prerequisite, _table
from ._manifest import Record, duration
from ._xml import number
from .models import ModuleMetadata


def pairs(value: str) -> dict[str, str]:
    return dict(part.split("=", 1) for part in value.split(";") if "=" in part)


def score_value(value: str | None) -> float | None:
    score = number(value.rstrip("%") if value else None)
    return score / 100 if score is not None and score > 1 else score


def expression(member: str, raw: str) -> Record | None:
    rule = _prerequisite(member, raw)
    if not rule:
        return None
    tokens = []
    ids = {}
    operators = {"|": "OR", "&": "AND", "!": "NOT"}
    for value in re.findall(r"\*?[^\s()!&|*]+|[()!&|]", raw):
        optional = value.startswith("*")
        value = value.lstrip("*")
        value = operators.get(value) or value
        if value.upper() in ("AND", "OR", "NOT"):
            value = value.upper()
            kind = "OPERATOR"
        elif value in ("(", ")"):
            kind = "LEFT_PAREN" if value == "(" else "RIGHT_PAREN"
        else:
            kind = "IDENTIFIER"
            ids[value] = None
        tokens.append(dict(value=value, optional=optional, unary=value == "NOT", type=kind))
    stack: list[Record] = []
    postfix = []
    for value in rule.postfix:
        kind = value if value in ("AND", "OR", "NOT") else "IDENTIFIER"
        arity = 0 if kind == "IDENTIFIER" else 1 if kind == "NOT" else 2
        children = stack[-arity:] if arity else []
        if arity:
            del stack[-arity:]
        stack.append(dict(type=kind, value=value, children=children))
        postfix.append(
            dict(
                value=value,
                type="OPERATOR" if arity else kind,
                unary=arity == 1,
                optional=value in rule.optional,
            )
        )
    return dict(
        ast=stack[0],
        mandatory=not rule.optional,
        optionalAuIds=rule.optional,
        postfixTokens=postfix,
        referencedAuIds=list(ids),
        rawExpression=raw,
        tokens=tokens,
    )


def project(row: Mapping[str, str], fields: str) -> Record:
    return {name: row.get(name.lower()) for name in fields.split()}


def aicc(files: Mapping[str, str], summary: ModuleMetadata) -> Record:
    base = summary.manifest_file[:-4].lower()
    names = {path.lower(): path for path in files}
    source = files[summary.manifest_file]
    course, description = _course(source)
    behavior, _ = _course(source, "[course_behavior]")
    crs = dict(
        Course=project(
            course,
            "Course_Creator Course_ID Course_Title Course_System Level "
            "Max_Fields_CST Max_Fields_ORT Total_AUs Total_Blocks Total_Complex_Obj "
            "Total_Objectives Version",
        ),
        Course_Behavior=project(
            behavior, "Max_Normal Mastery_Score Max_Time_Allowed Time_Limit_Action"
        ),
        Course_Description=(
            description
            + "\n" * max(0, len(source.splitlines()) - len(source.rstrip().splitlines()))
        )
        if description
        else None,
    )
    au, des, cst = (_table(files[names[base + ext]]) for ext in (".au", ".des", ".cst"))
    for ext, table, first in (
        (".au", au, "system_id"),
        (".des", des, "system_id"),
        (".cst", cst, "block"),
    ):
        if files[names[base + ext]].replace("\r\n", "\n").endswith("\n\n"):
            table.append({first: ""})
    descriptors = [project(row, "System_ID Developer_ID Title Description") for row in des]
    by_id = {row["System_ID"]: row for row in descriptors}
    pre, ort = (
        _table(files[names[base + ext]]) if base + ext in names else [] for ext in (".pre", ".ort")
    )
    graph: dict[str, list[str]] = {}
    for link in pre:
        src = link.get("source") or link.get("pre_from")
        dst = link.get("target") or link.get("post_to")
        if src and dst:
            graph.setdefault(src, []).append(dst)
    objectives: dict[str, Record] = {}
    associated: dict[str, list[str]] = {}
    for row in ort:
        key = row.get("objective_id")
        if not key:
            continue
        satisfied = row.get("satisfied_by_measure", "").lower()
        obj = objectives.setdefault(
            key,
            dict(
                id=key,
                description=row.get("objective_description"),
                associatedAuIds=[],
                minNormalizedMeasure=score_value(row.get("min_normalized_measure")),
                progressMeasureWeight=number(row.get("progress_measure_weight")),
                satisfiedByMeasure=satisfied in ("true", "1", "yes") if satisfied else None,
                statusMap=pairs(row.get("status_map", "")),
            ),
        )
        if au_id := row.get("au_system_id"):
            obj["associatedAuIds"].append(au_id)
            associated.setdefault(au_id, []).append(key)
    advanced = any(
        o["satisfiedByMeasure"] or o["progressMeasureWeight"] is not None
        for o in objectives.values()
    )
    attrs = {}
    structures = []
    children: dict[str, list[str]] = {}
    rules = {}
    original = _table(files[names[base + ".cst"]], preserve_header=True)
    for index, row in enumerate(cst):
        member = row.get("member")
        raw = row.get("prerequisites") or None
        if member and row.get("attributes"):
            attrs[member] = pairs(row["attributes"])
            if child := attrs[member].get("UR"):
                children.setdefault(member, []).append(child)
        structures.append(
            dict(
                block=row.get("block"),
                member=member,
                prerequisites=raw,
                attributesRaw=row.get("attributes") or None,
                additionalColumns={
                    k: v
                    for k, v in (original[index] if index < len(original) else {}).items()
                    if k.lower() not in ("block", "member", "prerequisites", "attributes")
                },
            )
        )
        if member and (block := row.get("block")) and block.upper() != "ROOT":
            children.setdefault(block, []).append(member)
        if raw and member:
            rules[member] = raw
    units = []
    parsed = []
    for row in au:
        unit = project(
            row,
            "AU_Password Command_Line Core_Vendor File_Name Mastery_Score Max_Score "
            "Max_Time_Allowed System_ID System_Vendor Time_Limit_Action Type web_launch",
        )
        identifier = unit["System_ID"]
        attr = attrs.get(identifier, {})
        for field, token in [("Max_Time_Allowed", "MT"), ("Time_Limit_Action", "TL")]:
            if token in attr:
                unit[field] = attr[token]
        override = None
        if "OPTIONAL" in attr:
            override = attr["OPTIONAL"].lower() not in ("true", "yes", "y", "1")
        if "MANDATORY" in attr:
            override = attr["MANDATORY"].lower() in ("true", "yes", "y", "1")
        criteria = None
        if any(k in attr for k in ("CA", "CL", "CR")):
            criteria = dict(
                completionAction=attr.get("CA"),
                completionLessonStatus=attr.get("CL"),
                completionResultStatus=attr.get("CR"),
                additionalRules={
                    k: v
                    for k, v in attr.items()
                    if k not in ("CA", "CL", "CR", "MT", "TL", "MANDATORY", "OPTIONAL")
                },
            )
        raw = rules.get(identifier)
        model = expression(identifier, raw) if raw else None
        if not unit["Mastery_Score"] and behavior.get("mastery_score"):
            unit["Mastery_Score"] = behavior["mastery_score"]
        unit.update(
            Descriptor=by_id.get(identifier) if identifier else None,
            Prerequisites=raw,
            completionCriteria=criteria,
            masteryScoreNormalized=score_value(unit["Mastery_Score"]),
            maxTimeAllowedNormalized=duration(unit["Max_Time_Allowed"])
            if unit["Max_Time_Allowed"]
            else None,
            timeLimitActionNormalized=unit["Time_Limit_Action"].split(",")
            if unit["Time_Limit_Action"]
            else [],
            prerequisiteModel=model,
            prerequisitesMandatoryOverride=override,
            prerequisiteOptionalAuIds=model["optionalAuIds"] if model else [],
            prerequisiteReferencedAuIds=model["referencedAuIds"] if model else [],
            prerequisitesMandatory=model["mandatory"] if model else False,
        )
        if model:
            parsed.append(
                dict(
                    assignableUnitId=identifier,
                    expression=model,
                    completionCriteria=criteria,
                    rawExpression=raw,
                    mandatory=model["mandatory"],
                    optionalAuIds=model["optionalAuIds"],
                    referencedAuIds=model["referencedAuIds"],
                    tokens=[t["value"] for t in model["tokens"]],
                    postfixTokens=[t["value"] for t in model["postfixTokens"]],
                )
            )
        units.append(unit)
    launch = summary.launch_url
    root = next((r for r in cst if r.get("block", "").upper() == "ROOT"), cst[0])
    params = next((u["web_launch"] for u in units if u["System_ID"] == root.get("member")), None)
    if params:
        launch += ("&" if "?" in launch else "?") + params
    manifest = dict(
        course=crs,
        assignableUnits=units,
        descriptors=descriptors,
        courseStructures=structures,
        prerequisitesTable=pre,
        objectivesRelationTable=ort,
        launchUrl=launch,
    )
    level = number(course.get("level")) or 1
    extended = any(
        u["masteryScoreNormalized"] is not None
        or u["maxTimeAllowedNormalized"] is not None
        or u["timeLimitActionNormalized"]
        for u in units
    )
    return dict(
        manifest=manifest,
        assignableUnitChildren=children,
        assignableUnitIds=[u["System_ID"] for u in units],
        assignableUnitNames=[u["File_Name"] for u in units],
        objectiveIds=list(objectives),
        objectiveMetadata=list(objectives.values()),
        objectivesByAu=associated,
        objectivesRelationCount=len(ort) or None,
        parsedPrerequisites=parsed,
        prerequisitesEdgeCount=len(pre) or None,
        prerequisitesGraph=graph,
        requiresLevel2=bool(pre or parsed or extended or level >= 2),
        requiresLevel3=bool(ort or level >= 3),
        requiresLevel4=advanced or level >= 4,
    )
