"""Recording provider for the shared storage checks. Run with PYTHONPATH=src."""
import io
import json
import sys

from elearnkit_parser import CachedFileAccess, ParserOptions, ParserRegistry, parse_access_json


class Storage:
    def __init__(self, root, files, fail):
        self.root, self.files, self.fail = root, files, fail
        self.reads = []

    def list_files(self, directory):
        return [p for p in self.files if not directory or p.startswith(directory + "/")]

    def file_exists(self, path):
        return path in self.files

    def total_size(self):
        return sum(map(len, self.files.values()))

    def open(self, path):
        self.reads.append(path)
        if path == self.fail:
            raise OSError("storage unavailable")
        return io.BytesIO(bytes(self.files[path]))


for line in sys.stdin:
    root, files, fail, options = json.loads(line)
    storage = Storage(root, files, fail)
    config = ParserOptions(options.get("maxManifestSize"), options.get("calculateModuleSize", False))
    try:
        if options.get("cache"):
            cache = CachedFileAccess(storage)
            wire = parse_access_json(cache, options=config)
            opened = list(storage.reads)
            if parse_access_json(cache, options=config) != wire or storage.reads != opened:
                raise ValueError("Cache changed output or reopened metadata")
            if options.get("clear"):
                cache.clear_caches()
                wire = parse_access_json(cache, options=config)
        elif options.get("registry"):
            wire = ParserRegistry().parse_json(storage, config)
        else:
            wire = parse_access_json(storage, options=config)
    except OSError:
        wire = None
    print(json.dumps([wire, storage.reads]))
