"""Read package metadata without extracting archives or loading course content."""

import os
import zlib
from io import BytesIO
from pathlib import Path
from typing import BinaryIO
from zipfile import BadZipFile, ZipFile

from .core import parse_package
from .models import ParseFailure, ParseResult

_MAX_BYTES = 16 * 1024 * 1024
_SUFFIXES = (".xml", ".crs", ".au", ".des", ".cst")
_MARKERS = {"xAPI.js", "sendStatement.js"}


def parse_zip(source: str | os.PathLike[str] | BinaryIO) -> ParseResult:
    """Inspect a ZIP path or seekable binary stream. The caller owns the stream."""
    files = {}
    remaining = _MAX_BYTES
    try:
        with ZipFile(source) as archive:
            for info in archive.infolist():
                name = info.filename
                if name in _MARKERS:
                    files[name] = ""
                elif name.lower().endswith(_SUFFIXES):
                    if name in files or info.file_size > remaining:
                        return ParseFailure("PARSE")
                    with archive.open(info) as stream:
                        data = stream.read(remaining + 1)
                    remaining -= len(data)
                    if remaining < 0:
                        return ParseFailure("PARSE")
                    files[name] = data.decode("utf-8-sig")
    except (BadZipFile, UnicodeError, RuntimeError, EOFError, zlib.error):
        return ParseFailure("PARSE")
    return parse_package(files)


def parse_bytes(data: bytes) -> ParseResult:
    """Inspect ZIP bytes entirely in memory."""
    return parse_zip(BytesIO(data))


def parse_path(path: str | os.PathLike[str]) -> ParseResult:
    """Inspect a directory or ZIP on disk. Filesystem errors propagate to the caller."""
    root = Path(path)
    if not root.is_dir():
        return parse_zip(root)

    files = {}
    remaining = _MAX_BYTES
    for folder, _, names in os.walk(root, onerror=_raise_os_error):
        for filename in names:
            entry = Path(folder) / filename
            name = entry.relative_to(root).as_posix()
            if name not in _MARKERS and not name.lower().endswith(_SUFFIXES):
                continue
            if entry.is_symlink() or not entry.is_file():
                continue
            if name in _MARKERS:
                files[name] = ""
                continue
            with entry.open("rb") as stream:
                data = stream.read(remaining + 1)
            remaining -= len(data)
            if remaining < 0:
                return ParseFailure("PARSE")
            try:
                files[name] = data.decode("utf-8-sig")
            except UnicodeError:
                return ParseFailure("PARSE")
    return parse_package(files)


def _raise_os_error(exc: OSError) -> None:
    raise exc
