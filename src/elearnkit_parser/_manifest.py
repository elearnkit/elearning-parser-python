"""Read the complete XML manifest using the shared field definitions."""

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import unquote
from xml.etree.ElementTree import Element

from ._bindings import MODELS
from ._scorm import _seconds, measure
from ._xml import external_xml, local, number

Record = dict[str, Any]


def duration(raw: str) -> Decimal | float:
    if raw.startswith("P") and ("Y" in raw or "M" in raw.partition("T")[0]):
        raw = "PT" + raw.partition("T")[2]
    if ":" in raw and not raw.startswith("P"):
        parts = raw.split(":")
        seconds = sum(float(part) * 60**i for i, part in enumerate(reversed(parts)))
    else:
        seconds = _seconds(raw)
    return Decimal(str(seconds)).quantize(Decimal("0.000000001")) if seconds else 0.0


def threshold(node: Element) -> Record:
    a = node.attrib
    text = (node.text or "").strip()
    simple = bool(text) and not {
        "minProgressMeasure",
        "progressWeight",
        "completedByMeasure",
    }.intersection(a)
    minimum = a.get("minProgressMeasure", text) or "1"
    return dict(
        completedByMeasure=a.get("completedByMeasure", str(simple)).lower() in ("true", "1"),
        minProgressMeasure=str(measure(minimum)),
        progressWeight=str(Decimal(a.get("progressWeight", "1")).copy_abs()),
    )


def context(node: Element) -> Any:
    return {
        local(child.tag): context(child) if len(child) else (child.text or "") for child in node
    }


class ManifestReader:
    def __init__(self, files: Mapping[str, str]) -> None:
        self.files = files

    def read(self, node: Element | None, kind: str) -> Any:
        if node is None:
            return None
        if kind == "threshold":
            return threshold(node)
        if kind == "context":
            return context(node)
        if kind in ("langStrings", "descriptions"):
            return {
                "langStrings": [
                    dict(
                        language=c.get("language", c.get("lang")),
                        value=(
                            (c.text or "").strip()
                            if kind == "descriptions"
                            else "\n".join(
                                line.strip() for line in (c.text or "").strip().splitlines()
                            )
                        )
                        or (None if c.attrib else ""),
                    )
                    for c in node
                    if c.tag.lower() in ("string", "langstring")
                ]
                or None
            }
        if kind == "single":
            first = next(iter(node), None)
            return {
                "langString": None
                if first is None
                else dict(
                    language=first.get("language", first.get("lang")),
                    value="\n".join(v.strip() for v in (first.text or "").strip().splitlines())
                    or None,
                )
            }
        if kind == "vocabulary" and node.find("value/langstring") is not None:
            return dict(source="", value="unknown" if node.tag == "role" else "UNKNOWN")
        if kind == "vocab":
            return next((child.text for child in node), node.text)
        if kind == "text":
            return node.text or ""
        result: Record = {}
        attributes = {k.lower(): v for k, v in node.attrib.items()}
        children: dict[str, list[Element]] = {}
        for child in node:
            children.setdefault(child.tag.lower(), []).append(child)
        for key, (name, field, default) in MODELS[kind].items():
            if kind in ("educational", "rights") and key == "descriptions":
                field = "descriptions"
            name = name.lower()
            if name == "metadataschema" and "metadatascheme" in children:
                name = "metadatascheme"
            if kind == "time" and name == "duration" and "datetime" in children:
                name = "datetime"
            if name == "appearance" and "appearence" in children:
                name = "appearence"
            matches = children.get(name, [])
            child = matches[-1] if matches else None
            raw = attributes.get(name)
            if name == "#":
                raw = node.text
            elif child is not None:
                raw = child.text or ""
            value: Any = default
            try:
                if field.startswith("*"):
                    value = [self.read(c, field[1:]) for c in matches] or None
                elif field == "text":
                    value = raw if raw is not None else default
                elif field == "bool":
                    if raw is not None:
                        value = raw.strip().lower() in ("true", "1")
                elif field in ("int", "float", "duration"):
                    if raw:
                        value = {"int": int, "float": number, "duration": duration}[field](raw)
                elif child is not None:
                    value = self.read(child, field)
            except (InvalidOperation, ValueError):
                value = default
            if field == "duration" and value is None and (raw is not None or kind == "time"):
                value = 0.0
            if isinstance(value, str):
                if key == "measureThreshold":
                    value = str(measure(value))
                elif key == "minimumPercent":
                    value = str(Decimal(value).normalize())
                elif key == "targetObjectiveID":
                    value = " ".join(unquote(value).split())
                elif key == "objectiveID" or (
                    kind.endswith("2004") and key in ("identifier", "identifierref", "default")
                ):
                    value = value.strip()
            result[key] = value
        if kind == "metadata" and (location := result["location"]):
            if location in self.files and location.lower().endswith(".xml"):
                result["lom"] = self.read(external_xml(self.files[location]), "lom")
        if kind in ("resource2004", "item2004", "org2004", "file") and result.get("metadata"):
            result["metadata"].pop("schema", None)
            result["metadata"].pop("schemaVersion", None)
        if kind == "meta":
            for contribution in result["contribute"] or []:
                contribution.pop("centities", None)
        if kind == "localized" and node.tag == "langstring" and result.get("value"):
            result["value"] = "\n".join(
                line.strip() for line in result["value"].strip().splitlines()
            )
        return result
