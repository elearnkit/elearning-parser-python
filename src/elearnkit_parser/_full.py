"""Full serialization of parsed packages, independent of the input adapter."""

import re
from collections.abc import Iterator, Mapping
from decimal import Decimal
from xml.etree.ElementTree import Element

from ._manifest import ManifestReader, Record
from ._scorm import normalize_2004_ids
from ._validation import fatal, scorm_issues, validation
from ._wire import encode
from ._xml import xml
from .core import parse_package
from .options import ParserOptions
from .models import ModuleMetadata, ParseFailure, Scorm2004Details


def enum_name(value: str) -> str:
    return re.sub(r"(?<=[a-z])(?=[A-Z])", "_", value).replace(",", "_").replace(" ", "_").upper()


def walk(nodes: list[Record] | None, children: str) -> Iterator[Record]:
    for node in nodes or []:
        yield node
        yield from walk(node.get(children), children)


def activities(reader: ManifestReader, root: Element, summary: ModuleMetadata) -> Record:
    if summary.module_type == "XAPI":
        activities = []
        for node in root.findall("activities/activity"):
            obj = reader.read(node, "activity")
            ns = "{https://elearnkit.dev/ns/tincan}"
            obj["extensions"] = {
                (e.get("key") or "").strip(): (e.text or "").strip()
                for e in node.findall(f"{ns}extensions/{ns}extension")
                if e.get("key")
            }
            activities.append(obj)
        first = activities[0]

        def localized(name: str) -> Record:
            return {v["lang"] or "und": v["value"] for v in first[name] or []}

        return dict(
            manifest=dict(activities=activities),
            activityType=first["type"],
            launchActivityId=first["id"],
            launchActivityUrl=summary.launch_url,
            localizedNames=localized("names"),
            localizedDescriptions=localized("descriptions"),
            localizedLaunches=localized("launches"),
        )
    manifest = reader.read(root, "cmi5")
    blocks = list(walk(manifest["blocks"], "nestedBlocks"))
    units = [u for group in [manifest, *blocks] for u in group["assignableUnits"] or []]
    details = summary.to_dict()["details"]

    def values(key: str) -> Record:
        return {u["id"]: u[key] for u in units if u[key] is not None}

    def label(unit: Record, name: str) -> str | None:
        strings = (unit.get(name) or {}).get("strings")
        return strings[0]["value"] if strings else None

    return dict(
        manifest=manifest,
        assignableUnitIds=[u["id"] for u in units],
        assignableUnitUrls=[u["url"] for u in units],
        auDetails={
            u["id"]: dict(
                title=label(u, "title"), description=label(u, "description"), url=u["url"]
            )
            for u in units
        },
        blockIds=[b["id"] for b in manifest["blocks"] or []],
        objectiveIds=[o["id"] for o in (manifest["objectives"] or {}).get("objectives") or []],
        activityTypes=values("activityType"),
        courseContextTemplate=manifest["course"]["contextTemplate"],
        assignableUnitContextTemplates=values("contextTemplate"),
        entitlementKeys=values("entitlementKey"),
        launchMethods={k: enum_name(v) for k, v in values("launchMethod").items()},
        launchParameters=values("launchParameters"),
        masteryScores=details["masteryScores"],
        moveOnCriteria=details["moveOn"],
    )


def hash_order(values: list[str | None]) -> list[str | None]:
    """Order string set entries by the backing hash table buckets."""
    unique = list(dict.fromkeys(values))
    capacity = 16
    while len(unique) * 4 > capacity * 3:
        capacity *= 2

    def bucket(key: str | None) -> int:
        if key is None:
            return 0
        h = 0
        data = key.encode("utf-16-be")
        for i in range(0, len(data), 2):
            h = (31 * h + int.from_bytes(data[i : i + 2], "big")) & 0xFFFFFFFF
        return (h ^ (h >> 16)) & (capacity - 1)

    return sorted(unique, key=bucket)


def sequencing(manifest: Record, items: list[Record], level: str, fourth: bool = False) -> Record:
    indicators = set()
    locations = manifest.get("xsi:schemaLocation", "").lower()
    for key in ("imsss", "adlseq", "adlnav"):
        if manifest.get("xmlns:" + key):
            indicators.add(key.upper() + "_NAMESPACE")
        if key in locations:
            indicators.add("SCHEMA_LOCATION_" + key.upper())
    resources = manifest["resources"]["resourceList"] or []
    manifest["scoids"] = hash_order([r["identifier"] for r in resources if r["scormtype"] == "sco"])
    if manifest["scoids"]:
        indicators.add("RESOURCE_SCO")
    controls = {}
    overrides = []
    delivery = {}
    thresholds = {}
    hidden = {}
    objectives: dict[str, None] = {}
    default = dict(tracked=True, completionSetByContent=False, objectiveSetByContent=False)
    sequences = []
    collection = (manifest.get("sequencingCollection") or {}).get("sequencingList")
    if collection:
        indicators.update(("SEQUENCING_COLLECTION", "COLLECTION_SEQUENCING_DEFINITION"))
        sequences.extend(collection)
    definitions = {seq["id"]: seq for seq in collection or [] if seq["id"]}
    for org in manifest["organizations"]["organizationList"]:
        if org["sequencing"]:
            indicators.update(("ORGANIZATION_SEQUENCING", "ACTIVITY_SEQUENCING"))
            sequences.append(org["sequencing"])
    for item in items:
        key = item["identifier"]
        if item["items"]:
            indicators.add("ITEM_HAS_CHILDREN")
        if not item["identifierref"]:
            indicators.add("ITEM_NO_IDENTIFIER_REF")
        if not item["visible"]:
            indicators.add("ITEM_IS_VISIBLE_FALSE")
        if threshold := item["completionThreshold"]:
            indicators.add("COMPLETION_THRESHOLD")
            if key:
                thresholds[key] = {
                    k: v if isinstance(v, bool) else Decimal(v) for k, v in threshold.items()
                    if not k.startswith("authored")
                }
        if nav := (item["presentation"] or {}).get("navigationInterface"):
            if nav["hideLMSUI"]:
                indicators.add("PRESENTATION_CONTROLS")
                if key:
                    hidden[key] = [enum_name(v) for v in nav["hideLMSUI"]]
        seq = item["sequencing"] or {}
        if seq:
            indicators.add("ACTIVITY_SEQUENCING")
            sequences.append(seq)
        if not key:
            continue
        inherited = definitions.get(seq.get("idRef"), {})
        if mode := seq.get("controlMode"):
            controls[key] = mode
        declared = seq.get("deliveryControls") or inherited.get("deliveryControls")
        delivery[key] = declared or default
        if delivery[key] != default or (fourth and declared is not None):
            overrides.append(key)
    for seq in sequences:
        for key, suffix in [
            ("controlMode", "CONTROL_MODE"),
            ("deliveryControls", "DELIVERY_CONTROLS"),
            ("rollupRules", "ROLLUP_RULES"),
            ("sequencingRules", "RULES"),
            ("objectives", "OBJECTIVES"),
            ("adlObjectives", "ADL_OBJECTIVES"),
            ("auxiliaryResources", "AUXILIARY_RESOURCES"),
            ("id", "ID"),
            ("idRef", "IDREF"),
            ("constrainChoiceConsiderations", "CONSTRAIN_CHOICE"),
            ("rollupConsiderations", "ROLLUP_CONSIDERATIONS"),
        ]:
            if seq[key]:
                indicators.add("SEQUENCING_" + suffix)
        limits = seq["limitConditions"] or {}
        if any(v for k, v in limits.items() if not k.startswith("authored")):
            indicators.add("SEQUENCING_LIMIT_CONDITIONS")
        if any(v and v != "never" for v in (seq["randomizationControls"] or {}).values()):
            indicators.add("SEQUENCING_RANDOMIZATION")
    # Global mappings are collected only from direct children of organizations.
    for item in (
        i for org in manifest["organizations"]["organizationList"] for i in org["items"] or []
    ):
        seq = item["sequencing"] or {}
        for group in ("objectives", "adlObjectives"):
            obj = seq.get(group) or {}
            for entry in [obj.get("primaryObjective"), *(obj.get("objectiveList") or [])]:
                if entry:
                    for mapping in entry.get("mapInfo") or entry.get("mapInfoList") or []:
                        if identifier := mapping.get("targetObjectiveID"):
                            objectives[identifier] = None
    manifest["globalObjectiveIds"] = list(objectives)
    return dict(
        activityDeliveryControls=delivery,
        deliveryControlOverrides=overrides,
        controlModes=controls,
        completionThresholds=thresholds,
        hideLmsUi=hidden,
        dataFromLms={
            i["identifier"]: i["dataFromLMS"]
            for i in items
            if i["identifier"] and i["dataFromLMS"] is not None
        },
        timeLimitActions={
            i["identifier"]: enum_name(i["timeLimitAction"])
            for i in items
            if i["identifier"] and i["timeLimitAction"]
        },
        hasSequencing=level == "FULL",
        sequencingIndicators=sorted(indicators),
        sequencingLevel=level,
    )


def read_manifest(reader: ManifestReader, root: Element, edition: str) -> Record:
    manifest: Record = {k: v for k, v in root.attrib.items() if k in ("identifier", "version")}
    for key in ("organizations", "resources"):
        manifest[key] = reader.read(root.find(key), key + edition)
    if (metadata := root.find("metadata")) is not None:
        manifest["metadata"] = reader.read(metadata, "metadata")
    if edition == "12" and root.get("base"):
        manifest["base"] = root.get("base")
    if edition == "2004":
        # Java binds ordinary prefix-named attributes here, ignoring xmlns declarations.
        for prefix in ("adlcp", "adlnav", "adlseq", "imsss"):
            if prefix in root.attrib:
                manifest["xmlns:" + prefix] = root.attrib[prefix]
        if "schemaLocation" in root.attrib:
            manifest["xsi:schemaLocation"] = root.get("schemaLocation")
        if (collection := root.find("sequencingCollection")) is not None:
            manifest["sequencingCollection"] = reader.read(collection, "sequenceCollection")
    if nested := root.findall("manifest"):
        children = [read_manifest(reader, node, edition) for node in nested]
        if edition == "2004":
            for child in children:
                if (child.get("organizations") or {}).get("organizationList") and child.get("resources"):
                    sequencing(child, [], "NONE")
        manifest["subManifests"] = children
    return manifest


def scorm(reader: ManifestReader, root: Element, summary: ModuleMetadata) -> Record:
    legacy = summary.module_type == "SCORM_12"
    edition = "12" if legacy else "2004"
    manifest = read_manifest(reader, root, edition)
    if not legacy:
        normalize_2004_ids(root)
    orgs = manifest["organizations"]["organizationList"]
    default = manifest["organizations"]["default"]
    selected = next((o for o in orgs if o["identifier"] == default), orgs[0])
    items = list(walk(selected["items"], "items"))
    if legacy:
        return dict(
            manifest=manifest,
            masteryScores={
                i["identifier"]: i["masteryScore"]
                for i in items
                if i["identifier"] and i["masteryScore"] is not None
            },
            prerequisites={
                i["identifier"]: i["prerequisites"]["value"]
                for i in items
                if i["identifier"] and i["prerequisites"] and i["prerequisites"]["value"]
            },
            customData={
                i["identifier"]: i["dataFromLMS"]
                for i in items
                if i["identifier"] and i["dataFromLMS"] is not None
            },
        )
    assert isinstance(summary.details, Scorm2004Details)
    return dict(
        manifest=manifest,
        **sequencing(manifest, items, summary.details.sequencing_level, reader.fourth),
    )


def parse_package_json(files: Mapping[str, str], *, base: str = "",
                       options: ParserOptions = ParserOptions()) -> str:
    """Serialize complete metadata and validation."""
    return _render(files, base, options, "full")


def parse_only_json(files: Mapping[str, str], *, base: str = "",
                    options: ParserOptions = ParserOptions()) -> str:
    """Extract metadata without running recoverable validation checks."""
    return _render(files, base, options, "metadata")


def validate_package_json(files: Mapping[str, str], *, base: str = "",
                          options: ParserOptions = ParserOptions()) -> str:
    """Return the validation object or a fatal error response."""
    return _render(files, base, options, "validation")


def _render(files: Mapping[str, str], base: str, options: ParserOptions, mode: str,
            size: int | None = None) -> str:
    summary = parse_package(files, options=options, validate=False)
    if isinstance(summary, ParseFailure):
        return encode(fatal(summary, base))
    issues = []
    if summary.module_type == "AICC":
        from ._full_aicc import aicc

        fields = aicc(files, summary)
    else:
        root = xml(files[summary.manifest_file])
        assert root is not None
        reader = ManifestReader(files, fourth=summary.edition == "SCORM_2004_4TH_EDITION")
        if summary.module_type.startswith("SCORM"):
            fields = scorm(reader, root, summary)
            if mode != "metadata":
                issues = scorm_issues(root, summary.module_type == "SCORM_12")
        else:
            fields = activities(reader, root, summary)
    fields.update(
        moduleType=summary.module_type,
        moduleEditionType=summary.edition,
        manifestFile=summary.manifest_file,
        xapiEnabled=summary.xapi_enabled,
        sizeOnDisk=size if summary.module_type.startswith("SCORM") and size is not None else -1,
    )
    if mode == "metadata":
        return encode(fields)
    result = validation(issues)
    if mode == "validation":
        return encode(result)
    return encode(dict(metadata=fields, valid=result["valid"], validation=result))
