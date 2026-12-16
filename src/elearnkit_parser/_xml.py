"""Read XML without loading external documents or processing document types."""

import math
import re
from xml.etree import ElementTree as ET

from ._elements import ELEMENTS


class _Builder(ET.TreeBuilder):
    def __init__(self, root_namespaces: set[str] | None = None) -> None:
        super().__init__()
        self.depth = 0
        self.root_namespaces = root_namespaces
        self.cmi5_namespace: str | None = None

    def start_ns(self, prefix: str, uri: str) -> None:
        if not self.depth and self.root_namespaces is not None:
            self.root_namespaces.add(uri)

    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise ET.ParseError("Document type declarations are unsupported")

    def start(self, tag: str, attrs: dict[str, str]) -> ET.Element:
        self.depth += 1
        if self.depth > 128:
            raise ET.ParseError("Too many nested elements")
        if self.depth == 1 and local(tag).lower() == "coursestructure":
            self.cmi5_namespace = tag.removesuffix(local(tag))
        # Foreign cmi5 attributes must not shadow an AU's own id or moveOn.
        if self.cmi5_namespace is None:
            attrs = {local(key): value for key, value in attrs.items()}
        return super().start(self._tag(tag), attrs)

    def _tag(self, tag: str) -> str:
        if self.cmi5_namespace is not None:
            if self.cmi5_namespace and not tag.startswith("{"):
                return "{}" + tag  # An explicit namespace reset is outside cmi5.
            return tag.removeprefix(self.cmi5_namespace)
        if tag.startswith('{http://www.adlnet.org/xsd/adlseq') and local(tag) == 'objectives':
            return 'adlObjectives'
        return tag if local(tag).lower() in {"extension", "extensions"} else local(tag)

    def end(self, tag: str) -> ET.Element:
        self.depth -= 1
        return super().end(self._tag(tag))


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def external_xml(source: str) -> ET.Element | None:
    # Legacy LOM writers sometimes leave a bare ampersand in a vCard or URL.
    root = xml(source)
    if root is not None or "&" not in source:
        return root
    # Skip each literal span in one pass. Delimiters inside it are ordinary text.
    closers = {"<!--": "-->", "<?": "?>", "<![CDATA[": "]]>"}
    opener = re.compile(r"<!--|<\?|<!\[CDATA\[")
    chunks = []
    offset = 0
    while True:
        match = opener.search(source, offset)
        end = match.start() if match else len(source)
        chunks.append(re.sub(r"&(?!#?[a-zA-Z0-9]+;)", "&amp;", source[offset:end]))
        if not match:
            return xml("".join(chunks))
        delimiter = closers[match[0]]
        close = source.find(delimiter, match.end())
        if close < 0:
            return None
        offset = close + len(delimiter)
        chunks.append(source[end:offset])


def _normalize(node: ET.Element) -> None:
    """Bind only recognized child names and retain the final spelling group."""
    names = ELEMENTS.get(node.tag)
    if not names:
        return
    kept = []
    last: dict[str, str | None] = {}
    for child in reversed(node):
        raw = child.tag
        tag = local(raw) if node.tag == "activity" else raw
        name = names.get(tag.lower()) if tag.isascii() else None
        if name:
            if node.tag != "activities" and last.setdefault(name, tag) != tag:
                last[name] = None
                continue
            child.tag = raw.removesuffix(tag) + name
            _normalize(child)
        kept.append(child)
    node[:] = kept[::-1]


def xml(source: str, root_namespaces: set[str] | None = None) -> ET.Element | None:
    try:
        root = ET.fromstring(source, parser=ET.XMLParser(target=_Builder(root_namespaces)))
        if root.tag.isascii():
            root.tag = ELEMENTS[""].get(root.tag.lower(), root.tag)
        _normalize(root)
        return root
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
