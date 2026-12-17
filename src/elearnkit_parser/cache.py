"""Bounded per-provider cache. Only a completed read can populate the byte cache."""

from collections import OrderedDict
from collections.abc import Callable
from io import BytesIO, RawIOBase
from typing import BinaryIO, cast

from .inputs import FileAccess


class _RecordingReader(RawIOBase):
    def __init__(self, source: BinaryIO, limit: int, save: Callable[[bytes], None]):
        self._source = source
        self._limit = limit
        self._save = save
        self._pending: bytearray | None = bytearray()

    def readable(self) -> bool:
        return True

    def read(self, size: int = -1) -> bytes:
        if self.closed:
            raise ValueError("I/O operation on closed stream")
        try:
            data = self._source.read(size)
        except Exception:
            self._pending = None
            raise
        if self._pending is not None and size != 0:
            if len(data) + len(self._pending) > self._limit:
                self._pending = None
            else:
                self._pending.extend(data)
                if not data or size < 0:
                    self._save(bytes(self._pending))
                    self._pending = None
        return data

    def readinto(self, buffer) -> int:
        with memoryview(buffer).cast("B") as view:
            if view.readonly:
                raise TypeError("readinto requires a writable buffer")
            data = self.read(view.nbytes)
            view[:len(data)] = data
            return len(data)

    def close(self) -> None:
        if not self.closed:
            self._pending = None
            try:
                self._source.close()
            finally:
                super().close()


class CachedFileAccess:
    """Cache listings, existence checks and completed bodies for one stable package."""

    def __init__(self, source: FileAccess, max_entries: int = 128, max_bytes: int = 16 << 20):
        if max_entries < 1 or max_bytes < 0:
            raise ValueError("Expected a positive entry count and nonnegative byte budget")
        self._source = source
        self._limit = max_entries
        self._budget = max_bytes
        self._epoch = 0
        self._cache: OrderedDict[tuple[str, str], object] = OrderedDict()
        self._bytes = self._hits = self._misses = 0

    @property
    def root(self) -> str:
        """Storage prefix used to resolve package-relative paths."""
        return self._source.root

    @property
    def statistics(self) -> dict[str, int]:
        """Snapshot of cache hits, misses, entry count and cached file body bytes."""
        return dict(hits=self._hits, misses=self._misses, entries=len(self._cache),
                    bytes=self._bytes)

    def _lookup(self, key: tuple[str, str]):
        if key not in self._cache:
            self._misses += 1
            return None
        self._hits += 1
        self._cache.move_to_end(key)
        return self._cache[key]

    def _save(self, key: tuple[str, str], value: object) -> None:
        old = self._cache.pop(key, None)
        if isinstance(old, bytes):
            self._bytes -= len(old)
        if isinstance(value, bytes):
            self._bytes += len(value)
        self._cache[key] = value
        while len(self._cache) > self._limit or self._bytes > self._budget:
            _, old = self._cache.popitem(last=False)
            if isinstance(old, bytes):
                self._bytes -= len(old)

    def file_exists(self, path: str) -> bool:
        """Check whether a package-relative file exists."""
        key = ("exists", path)
        found = self._lookup(key)
        if found is None:
            found = self._source.file_exists(path)
            self._save(key, found)
        return bool(found)

    def list_files(self, directory: str) -> tuple[str, ...]:
        """List files recursively. An empty directory selects the whole package."""
        key = ("list", directory)
        names = self._lookup(key)
        if names is None:
            names = tuple(self._source.list_files(directory))
            self._save(key, names)
        return cast(tuple[str, ...], names)

    def open(self, path: str) -> BinaryIO:
        """Open a fresh reader at the start of a package file."""
        key = ("body", path)
        data = self._lookup(key)
        if isinstance(data, bytes):
            return BytesIO(data)
        epoch = self._epoch

        def save(value: bytes) -> None:
            if self._epoch == epoch:
                self._save(key, value)

        return cast(BinaryIO, _RecordingReader(self._source.open(path), self._budget, save))

    def total_size(self) -> int | None:
        """Return the package size in bytes when available."""
        return getattr(self._source, "total_size", lambda: None)()

    def clear_caches(self) -> None:
        """Discard cached data and forward the request to the provider."""
        self._epoch += 1
        self._cache.clear()
        self._bytes = 0
        getattr(self._source, "clear_caches", lambda: None)()
