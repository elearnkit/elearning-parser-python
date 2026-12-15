"""Read package metadata without extracting archives or loading course content."""

import os
import stat
import zlib
from collections.abc import Iterator, Mapping
from io import BytesIO
from lzma import LZMAError
from pathlib import Path
from typing import BinaryIO
from zipfile import ZIP_BZIP2, BadZipFile, ZipFile

from .core import parse_package
from .models import ParseFailure, ParseResult

_MAX_BYTES = 16 * 1024 * 1024
_SUFFIXES = (".xml", ".crs", ".au", ".des", ".cst", ".ort", ".pre")
_MARKERS = {"xAPI.js", "sendStatement.js"}


class _Metadata(Mapping[str, str]):
    """Decode only documents the selected format actually uses."""

    def __init__(self, entries: dict[str, bytes]) -> None:
        self.entries = entries

    def __iter__(self) -> Iterator[str]:
        return iter(self.entries)

    def __len__(self) -> int:
        return len(self.entries)

    def __contains__(self, key: object) -> bool:
        return key in self.entries

    def __getitem__(self, key: str) -> str:
        return self.entries[key].decode("utf-8-sig")


def _parse(entries: dict[str, bytes], full: bool, base: str = "") -> ParseResult | str:
    try:
        if full:
            from ._full import parse_package_json

            return parse_package_json(_Metadata(entries), base=base)
        return parse_package(_Metadata(entries))
    except UnicodeDecodeError:
        return ParseFailure("PARSE")


def _archive(source: str | os.PathLike[str] | BinaryIO, full: bool) -> ParseResult | str:
    """Inspect a ZIP path or seekable binary stream. The caller owns the stream."""
    files = {}
    remaining = _MAX_BYTES
    try:
        with ZipFile(source) as archive:
            paths = [entry.filename for entry in archive.infolist() if not entry.is_dir()]
            first = paths[0].partition("/")[0] if paths else ""
            prefix = first + "/" if first not in ("", ".", "..") else ""
            if not all(path.startswith(prefix) for path in paths):
                prefix = ""
            for info in archive.infolist():
                name = info.filename.removeprefix(prefix)
                if name in _MARKERS:
                    files[name] = b""
                elif name.lower().endswith(_SUFFIXES):
                    if name in files or info.file_size > remaining:
                        return ParseFailure("PARSE")
                    with archive.open(info) as stream:
                        try:
                            data = stream.read(remaining + 1)
                        except OSError as exc:
                            # BZIP2 reports malformed compressed data without an errno.
                            if info.compress_type == ZIP_BZIP2 and exc.errno is None:
                                return ParseFailure("PARSE")
                            raise
                    remaining -= len(data)
                    if remaining < 0:
                        return ParseFailure("PARSE")
                    files[name] = data
    except (BadZipFile, UnicodeError, RuntimeError, EOFError, zlib.error, LZMAError):
        return ParseFailure("PARSE")
    return _parse(files, full, prefix.rstrip("/"))


def parse_bytes(data: bytes) -> ParseResult:
    """Inspect ZIP bytes entirely in memory."""
    return parse_zip(BytesIO(data))


def _path(path: str | os.PathLike[str], full: bool) -> ParseResult | str:
    """Inspect a directory or ZIP on disk. Filesystem errors propagate to the caller."""
    root = Path(path)
    if not root.is_dir():
        return _archive(root, full)

    files = {}
    remaining = _MAX_BYTES
    for folder, _, names in os.walk(root, onerror=_raise_os_error):
        for filename in names:
            entry = Path(folder) / filename
            name = entry.relative_to(root).as_posix()
            if name not in _MARKERS and not name.lower().endswith(_SUFFIXES):
                continue
            if not stat.S_ISREG(entry.lstat().st_mode):
                continue
            if name in _MARKERS:
                files[name] = b""
                continue
            with entry.open("rb") as stream:
                data = stream.read(remaining + 1)
            remaining -= len(data)
            if remaining < 0:
                return ParseFailure("PARSE")
            files[name] = data
    return _parse(files, full, str(root.absolute()))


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
