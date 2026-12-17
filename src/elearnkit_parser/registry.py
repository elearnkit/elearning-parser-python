"""Per-instance format selection and parsing over caller-provided storage."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from io import BytesIO
from typing import BinaryIO

from .core import detect_module_type
from .inputs import FileAccess, _MAX_BYTES, parse_access_json
from .options import ParserOptions

Detector = Callable[[FileAccess], str | None]
Parser = Callable[[FileAccess, ParserOptions], str]
_BUILTINS = ("SCORM_12", "SCORM_2004", "CMI5", "AICC", "XAPI")


@dataclass(frozen=True)
class DetectorPlugin:
    """Registration handle for one format detector."""
    name: str
    priority: int
    detect: Detector


class DetectionError(ValueError):
    """No detector matched or its parser is unavailable."""


class _InvalidManifest(DetectionError):
    """The selected SCORM file is not UTF-8."""


class _Package:
    """Share one listing and one bounded SCORM read across built-in operations."""

    def __init__(self, access: FileAccess, limit: int | None):
        self.source = access
        self.root = access.root
        self.limit = _MAX_BYTES if limit is None else min(limit, _MAX_BYTES)
        self.names: tuple[str, ...] | None = None
        self.manifest: bytes | None = None
        self.edition: str | None = None
        self.selected: str | None = None

    def list_files(self, directory: str) -> Iterable[str]:
        if directory:
            return self.source.list_files(directory)
        if self.names is None:
            self.names = tuple(self.source.list_files(""))
        if self.selected is None or self.selected.startswith("SCORM"):
            return self.names
        if self.selected == "AICC":
            return [p for p in self.names if not p.lower().endswith(".xml")]
        target = "cmi5.xml" if self.selected == "CMI5" else "tincan.xml"
        return [p for p in self.names if p in (target, "xAPI.js", "sendStatement.js")]

    def file_exists(self, path: str) -> bool:
        return self.source.file_exists(path)

    def total_size(self) -> int | None:
        return getattr(self.source, "total_size", lambda: None)()

    def open(self, path: str) -> BinaryIO:
        if path == "imsmanifest.xml" and self.manifest is not None:
            return BytesIO(self.manifest)
        return self.source.open(path)

    def scorm(self) -> str | None:
        if self.edition is not None:
            return self.edition
        if "imsmanifest.xml" not in self.list_files(""):
            return None
        data = bytearray()
        with self.source.open("imsmanifest.xml") as stream:
            while chunk := stream.read(min(65536, self.limit + 1 - len(data))):
                data.extend(chunk)
                if len(data) > self.limit:
                    raise DetectionError("Manifest exceeds the configured limit")
        self.manifest = bytes(data)
        try:
            source = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise _InvalidManifest("Invalid UTF-8 SCORM manifest") from exc
        kind = detect_module_type({"imsmanifest.xml": source})
        if kind is None:
            raise DetectionError("Unrecognized SCORM manifest")
        self.edition = kind
        return kind


class ParserRegistry:
    """Higher priorities run first. A registration token removes only its own detector."""

    def __init__(self) -> None:
        self._plugins: list[DetectorPlugin] = []
        self._parsers: dict[str, Parser | None] = dict.fromkeys(_BUILTINS)
        self.register_detector("SCORM", 100, self._scorm)
        self.register_detector("cmi5", 90, lambda a: "CMI5" if "cmi5.xml" in a.list_files("") else None)
        self.register_detector("AICC", 80, self._aicc)
        self.register_detector("Tin Can", 40, lambda a: "XAPI" if "tincan.xml" in a.list_files("") else None)

    @staticmethod
    def _scorm(access: FileAccess) -> str | None:
        if isinstance(access, _Package):
            return access.scorm()
        return _Package(access, None).scorm()

    @staticmethod
    def _aicc(access: FileAccess) -> str | None:
        paths = [p.lower() for p in access.list_files("") if "/" not in p]
        return "AICC" if any(p.endswith(".crs") for p in paths) and any(
            p.endswith(".au") for p in paths) else None

    @property
    def plugins(self) -> tuple[DetectorPlugin, ...]:
        """List detectors in execution order, highest priority first."""
        return tuple(self._plugins)

    def register_detector(self, name: str, priority: int, detect: Detector) -> DetectorPlugin:
        """Register a detector and return its handle for later removal."""
        if not callable(detect):
            raise TypeError("Expected a detector")
        plugin = DetectorPlugin(name, priority, detect)
        self._plugins.append(plugin)
        self._plugins.sort(key=lambda p: -p.priority)
        return plugin

    def unregister_detector(self, plugin: DetectorPlugin) -> bool:
        """Remove a detector by handle and report whether it was registered."""
        for index, item in enumerate(self._plugins):
            if item is plugin:
                del self._plugins[index]
                return True
        return False

    def register_parser(self, kind: str, parser: Parser) -> None:
        """Set or replace the parser for a detected format."""
        if not kind or not callable(parser):
            raise ValueError("Expected a module type and parser")
        self._parsers[kind] = parser

    def unregister_parser(self, kind: str) -> bool:
        """Remove the parser for a format and report whether it was registered."""
        if kind not in self._parsers:
            return False
        del self._parsers[kind]
        return True

    def _select(self, package: _Package) -> str:
        for plugin in self.plugins:
            kind = plugin.detect(package)
            if kind is not None:
                return kind
        raise DetectionError("No detector matched the package")

    def detect(self, access: FileAccess, options: ParserOptions = ParserOptions()) -> str:
        """Return the first matching format or fail if no detector matches."""
        return self._select(_Package(access, options.max_manifest_size))

    def parse_json(self, access: FileAccess, options: ParserOptions = ParserOptions()) -> str:
        """Detect the format and invoke its registered JSON parser."""
        package = _Package(access, options.max_manifest_size)
        try:
            kind = self._select(package)
        except _InvalidManifest:
            # Reuse the captured bytes and the normal package-error serializer.
            return parse_access_json(package, options=options)
        if kind not in self._parsers:
            raise DetectionError(f"No parser registered for {kind}")
        parser = self._parsers[kind]
        if parser is not None:
            return parser(access, options)
        if kind.startswith("SCORM_") and package.scorm() != kind:
            raise DetectionError("Selected SCORM type conflicts with manifest")
        package.selected = kind
        return parse_access_json(package, options=options)
