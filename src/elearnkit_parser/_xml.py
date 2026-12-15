"""Read XML without loading external documents or processing document types."""

import math
from xml.etree import ElementTree as ET


class _Builder(ET.TreeBuilder):
    def __init__(self, root_namespaces: set[str] | None = None) -> None:
        super().__init__()
        self.depth = 0
        self.root_namespaces = root_namespaces

    def start_ns(self, prefix: str, uri: str) -> None:
        if not self.depth and self.root_namespaces is not None:
            self.root_namespaces.add(uri)

    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise ET.ParseError("Document type declarations are unsupported")

    def start(self, tag: str, attrs: dict[str, str]) -> ET.Element:
        self.depth += 1
        if self.depth > 128:
            raise ET.ParseError("Too many nested elements")
        # Use local names for core metadata while retaining extension namespaces.
        if local(tag) not in {"extension", "extensions"}:
            tag = local(tag)
        return super().start(tag, {local(key): value for key, value in attrs.items()})

    def end(self, tag: str) -> ET.Element:
        self.depth -= 1
        return super().end(tag if local(tag) in {"extension", "extensions"} else local(tag))


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def xml(source: str, root_namespaces: set[str] | None = None) -> ET.Element | None:
    try:
        return ET.fromstring(source, parser=ET.XMLParser(target=_Builder(root_namespaces)))
    except ET.ParseError:
        return None


def text(element: ET.Element | None, path: str = ".") -> str:
    if element is None:
        return ""
    return (element.findtext(path) or "").strip()


def number(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        parsed = float(value)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None
