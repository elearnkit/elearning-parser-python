"""Read package metadata without extracting archives or loading course content."""

import os
import stat
import zlib
from collections.abc import Callable, Iterable, Iterator, Mapping
from io import BytesIO
from lzma import LZMAError
from pathlib import Path
from typing import BinaryIO, Protocol
from zipfile import ZIP_BZIP2, BadZipFile, ZipFile

from .core import parse_package
from .options import ParserOptions
from .models import ParseFailure, ParseResult

_MAX_BYTES = 16 * 1024 * 1024
_SUFFIXES = (".xml", ".crs", ".au", ".des", ".cst", ".ort", ".pre")
_MARKERS = {"xAPI.js", "sendStatement.js"}


class FileAccess(Protocol):
    """Caller-owned package with root-relative POSIX file names and fresh binary streams."""

    @property
    def root(self) -> str:
        """Storage prefix used to resolve package-relative paths."""
        ...

    def list_files(self, directory: str) -> Iterable[str]:
        """List files recursively. An empty directory selects the whole package."""
        ...

    def file_exists(self, path: str) -> bool:
        """Check whether a package-relative file exists."""
        ...

    def open(self, path: str) -> BinaryIO:
        """Open a fresh reader at the start of a package file."""
        ...


def full_path(access: FileAccess, path: str) -> str:
    """Prefix a relative key with the provider root. A leading slash is stripped and bypasses the root."""
    if path.startswith("/"):
        return path[1:]
    return f"{access.root}/{path}" if access.root else path


def file_exists_batch(access: FileAccess, paths: Iterable[str]) -> dict[str, bool]:
    """Use a provider batch operation when available."""
    paths = list(dict.fromkeys(paths))
    batch = getattr(access, "file_exists_batch", None)
    if batch is not None:
        return batch(paths)
    return {name: access.file_exists(name) for name in paths}


class _InvalidPackage(Exception):
    pass


class _Metadata(Mapping[str, str]):
    """Read each selected document at most once, within a shared byte budget."""

    def __init__(self, names: Iterable[str], reader: Callable[[str], BinaryIO],
                 limit: int | None = None) -> None:
        self.entries: dict[str, str | None] = {}
        self.limit = limit
        self.reader = reader
        self.remaining = _MAX_BYTES
        for name in names:
            if "\\" in name or any(part in ("", ".", "..") for part in name.split("/")):
                continue
            if name in _MARKERS:
                self.entries[name] = ""
            elif name.lower().endswith(_SUFFIXES):
                if name in self.entries:
                    raise _InvalidPackage
                self.entries[name] = None

    def __iter__(self) -> Iterator[str]:
        return iter(self.entries)

    def __len__(self) -> int:
        return len(self.entries)

    def __contains__(self, key: object) -> bool:
        return key in self.entries

    def __getitem__(self, key: str) -> str:
        value = self.entries[key]
        if value is None:
            data = bytearray()
            budget = self.remaining
            if self.limit is not None and key in ("imsmanifest.xml", "cmi5.xml", "tincan.xml"):
                budget = min(budget, self.limit)
            with self.reader(key) as stream:
                while chunk := stream.read(min(budget + 1, 65536)):
                    self.remaining -= len(chunk)
                    budget -= len(chunk)
                    if budget < 0:
                        raise _InvalidPackage
                    data.extend(chunk)
            try:
                value = data.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise _InvalidPackage from exc
            self.entries[key] = value
        return value


def _parse(names: Iterable[str], reader: Callable[[str], BinaryIO],
           full: bool, base: str) -> ParseResult | str:
    try:
        files = _Metadata(names, reader)
        if full:
            from ._full import parse_package_json

            return parse_package_json(files, base=base)
        return parse_package(files)
    except _InvalidPackage:
        return ParseFailure("PARSE")


def parse_access(access: FileAccess) -> ParseResult:
    """Parse a custom provider. Listing and read errors propagate."""
    result = _parse(access.list_files(""), access.open, False, access.root)
    assert not isinstance(result, str)
    return result


def parse_access_json(access: FileAccess, *, options: ParserOptions = ParserOptions()) -> str:
    """Return complete metadata and validation through the same provider."""
    from ._full import _render

    try:
        files = _Metadata(access.list_files(""), access.open, options.max_manifest_size)
        size = None
        if options.calculate_module_size and "imsmanifest.xml" in files:
            try:
                value = getattr(access, "total_size", lambda: None)()
                if type(value) is int and value >= 0:
                    size = value
            except OSError:
                pass
        return _render(files, access.root, options, "full", size)
    except _InvalidPackage:
        return _json(ParseFailure("PARSE"))


def _archive(source: str | os.PathLike[str] | BinaryIO, full: bool) -> ParseResult | str:
    try:
        with ZipFile(source) as archive:
            paths = [entry.filename for entry in archive.infolist() if not entry.is_dir()]
            first = paths[0].partition("/")[0] if paths else ""
            prefix = first + "/" if first not in ("", ".", "..") else ""
            if not all(path.startswith(prefix) for path in paths):
                prefix = ""

            current = None

            def read(name: str) -> BinaryIO:
                nonlocal current
                current = archive.getinfo(prefix + name)
                return archive.open(current)

            names = (path.removeprefix(prefix) for path in paths)
            try:
                return _parse(names, read, full, prefix.rstrip("/"))
            except OSError as exc:
                if exc.errno is None and current is not None and current.compress_type == ZIP_BZIP2:
                    return ParseFailure("PARSE")
                raise
    except (BadZipFile, UnicodeError, RuntimeError, EOFError, zlib.error, LZMAError):
        return ParseFailure("PARSE")


def parse_bytes(data: bytes) -> ParseResult:
    """Inspect ZIP bytes entirely in memory."""
    return parse_zip(BytesIO(data))


def _path(path: str | os.PathLike[str], full: bool) -> ParseResult | str:
    """Inspect a directory or ZIP on disk. Filesystem errors propagate to the caller."""
    root = Path(path)
    if not root.is_dir():
        return _archive(root, full)

    paths = {}
    for folder, _, names in os.walk(root, onerror=_raise_os_error):
        for filename in names:
            entry = Path(folder) / filename
            name = entry.relative_to(root).as_posix()
            if name not in _MARKERS and not name.lower().endswith(_SUFFIXES):
                continue
            if not stat.S_ISREG(entry.lstat().st_mode):
                continue
            paths[name] = entry
    return _parse(paths, lambda name: paths[name].open("rb"), full, str(root.absolute()))


def _raise_os_error(exc: OSError) -> None:
    raise exc


def parse_zip(source: str | os.PathLike[str] | BinaryIO) -> ParseResult:
    """Inspect a ZIP path or seekable binary stream without extracting it."""
    result = _archive(source, False)
    assert not isinstance(result, str)
    return result


def parse_path(path: str | os.PathLike[str]) -> ParseResult:
    """Inspect a directory or ZIP on disk."""
    result = _path(path, False)
    assert not isinstance(result, str)
    return result


def _json(result: ParseResult | str) -> str:
    if isinstance(result, str):
        return result
    from ._validation import fatal
    from ._wire import encode

    assert isinstance(result, ParseFailure)
    return encode(fatal(result, ""))


def parse_path_json(path: str | os.PathLike[str]) -> str:
    """Serialize all metadata and validation for a directory or ZIP."""
    return _json(_path(path, True))


def parse_zip_json(source: str | os.PathLike[str] | BinaryIO) -> str:
    """Serialize all metadata and validation from a ZIP stream or file."""
    return _json(_archive(source, True))


def parse_bytes_json(data: bytes) -> str:
    """Serialize all metadata and validation from an in-memory ZIP."""
    return parse_zip_json(BytesIO(data))
