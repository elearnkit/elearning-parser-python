# eLearning Parser for Python

Inspect a SCORM 1.2, SCORM 2004, AICC, cmi5 or Tin Can course before importing
it. Read launch metadata and validation diagnostics from a directory, a ZIP,
a binary stream or an in-memory mapping. The parser uses Python 3.11+ and the
standard library. It never executes course content or uploads the package.

## Install

Install [elearnkit-parser from PyPI](https://pypi.org/project/elearnkit-parser/) with Python 3.11 or later.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install elearnkit-parser
```

Import the package as `elearnkit_parser`. The
[installation guide](https://github.com/elearnkit/elearning-parser-python/blob/v0.2.1/INSTALL.md)
also covers pinned installs and GitHub build provenance.

Alternatively, install from a checkout.

```sh
git clone https://github.com/elearnkit/elearning-parser-python.git
python3 -m venv .venv
source .venv/bin/activate
python -m pip install ./elearning-parser-python
```

## Inspect a course

```python
import json
from elearnkit_parser import ParseFailure, parse_path

result = parse_path("course.zip")
if isinstance(result, ParseFailure):
    print("No usable course metadata", result.error)
else:
    print(result.module_type, result.title, result.launch_url)
    if result.errors:
        print("Resolve validation errors before importing this course")

for issue in result.diagnostics:
    print(issue.severity, issue.code, issue.location)

print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
```

A `ParseFailure` has an `error` of `DETECTION` for an unidentified course or
`PARSE` for a package that could not be read as a course. A `ModuleMetadata`
result may still contain validation errors. Both expose `errors` and `warnings`
as code lists and `diagnostics` as structured records. The diagnostic location
is the package-relative manifest name. Filesystem errors such as missing paths
raise `OSError`.

## Choose an input

| Function | Input |
| --- | --- |
| `parse_path(path)` | A directory or ZIP path as a string or path-like object |
| `parse_zip(source)` | A ZIP path or seekable binary stream owned by the caller |
| `parse_bytes(data)` | ZIP bytes already in memory |
| `parse_package(files)` | A mapping of package-relative paths to decoded text |

The storage-independent `parse_package` function uses forward slashes and
expects the manifest at the package root. Include referenced LOM files and
the names of any `xAPI.js` or `sendStatement.js` markers. Empty marker values
are sufficient. Applications can populate the mapping from their own storage.
External LOM locations must use package-relative paths with an `.xml` suffix.
Relative dot segments are resolved inside the package. Optional files with
other extensions are outside the supported metadata set.

```python
from elearnkit_parser import ModuleMetadata, Scorm12Details, parse_package

course = parse_package({
    "imsmanifest.xml": """<manifest identifier="atlas" xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_rootv1p2">
      <metadata><schema>ADL SCORM</schema><schemaversion>1.2</schemaversion></metadata>
      <organizations default="main"><organization identifier="main">
        <title>Reading maps</title>
        <item identifier="quiz" identifierref="r">
          <title>Quiz</title><adlcp:masteryscore>80</adlcp:masteryscore>
        </item>
      </organization></organizations>
      <resources><resource identifier="r" type="webcontent" adlcp:scormtype="sco" href="quiz.html"/></resources>
    </manifest>"""
})
if isinstance(course, ModuleMetadata) and isinstance(course.details, Scorm12Details):
    print(course.details.mastery_scores["quiz"])
```

The ZIP and directory adapters read UTF-8 XML and AICC metadata with a combined
16 MiB limit. ZIP contents stay in memory without extraction. Directory scans
skip symbolic links. The limit applies to metadata, not the size of the package
or its media. The library reports selected metadata and diagnostics. It does
not certify a course, check that every linked asset exists or play course content.

## Format details

| Type of `result.details` | Fields |
| --- | --- |
| `Scorm12Details` | Mastery scores, prerequisite expressions and timeout actions by item |
| `Scorm2004Details` | Sequencing level, thresholds, primary objectives, rollup actions and hidden navigation |
| `AiccDetails` | Ordered AU IDs, prerequisites in postfix form and optional references |
| `Cmi5Details` | AU IDs, move-on criteria, scores and course and unit context templates |
| `TinCanDetails` | Activity IDs, type, localized names and launches, eLearnKit text extensions |

Use `result.to_dict()` to project the typed Python result to the shared protocol
3 response. This converts model fields to camel case, preserves course-defined
keys and omits empty optional maps.

AICC prerequisite expressions reserve the words `AND`, `OR` and `NOT` in
any capitalization as operators. Use distinct system IDs for referenced units.
Out-of-range mastery scores and unsupported optional control values are omitted
from format maps. These maps describe supported declarations and do not replace
validation against the originating standard.

## Complete JSON

```python
from elearnkit_parser import parse_path_json

record = parse_path_json("course.zip")
wire = record.encode("utf-8")
```

Use `parse_package_json`, `parse_bytes_json` or `parse_zip_json` for decoded
entries, bytes or ZIP streams. These functions return the complete JSON
record defined by the [shared specification](https://github.com/elearnkit/elearning-parser-spec),
including nested metadata and validation. Fatal outcomes include an error
category and any available validation. Retain the original string for exact
comparisons because a JSON round trip can change decimal scale and key order.
The typed summary still supplies convenience fields such as title and launch URL.
Directory errors can include the absolute package path in a validation message.

For SCORM 2004 fourth edition, the full manifest adds nullable authored
attributes and effective values. Use `effectiveWriteSharedData` on each map,
`effectiveConditionCombination` on each condition group and
`authoredAttemptAbsoluteDurationLimit` on limit conditions. A null authored
value means omission. Missing keys indicate unavailable evidence. The original
fields retain legacy defaults and numeric seconds. Strict draft 8 consumers
can use the parser specification's `runner/draft8.py` filter.

Draft 10 adds nullable authored strings for the original threshold text,
decimal controls and objective map targets. The nullable boolean
`authoredCompletedByMeasure` distinguishes false from omission. Use
`authoredTargetObjectiveID` for exact identity. Only IMS maps supply
satisfaction and normalized measure. Use only ADL maps for completion, progress
and scores. On IMS maps, ignore the legacy `readCompletionStatus` (default
`true`) and `writeCompletionStatus` (default `false`) fields. Keep local and
referenced groups separate, including empty objects. See the parser
specification's `specification/contract.md` for the
field map and `runner/draft9.py` for the previous wire shape.

## Verification

Run these commands from the repository root. The native tests use the standard
library. The shared runner needs its own dependencies from the
[pinned parser specification](https://github.com/elearnkit/elearning-parser-spec/tree/ae75010a365763229aa5057aa0e670d1ee75cb2a).

```sh
PYTHONPATH=src python3 -W error -m unittest discover -s tests
git clone https://github.com/elearnkit/elearning-parser-spec.git ../elearning-parser-spec
git -C ../elearning-parser-spec checkout --detach ae75010a365763229aa5057aa0e670d1ee75cb2a
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r ../elearning-parser-spec/requirements.txt
./scripts/check-parser-spec.sh ../elearning-parser-spec
```

The shared runner checks 381 packages in both directory and ZIP form against
draft 0.6.0-draft.11. All expected results belong to the specification repository.

## License

[Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for the TypeScript adaptation.

## Caller-provided storage

Pass a `FileAccess` provider to `parse_access` or `parse_access_json`. Provide a
string `root`, recursive `list_files(directory)`, `file_exists(path)` and
`open(path)` returning a fresh binary stream. All names are relative to the root.
The parser closes the streams and propagates I/O errors. The helpers `full_path`
and `file_exists_batch` resolve storage keys and group lookups. See the
[recording example](scripts/storage_adapter.py).

## Independent parser operations

Use `detect_module_type(files)`, `parse_only_json(files)` or
`validate_package_json(files)` with a decoded mapping. The JSON functions
preserve full fatal error responses. Supply `options=ParserOptions(max_manifest_size=1048576)`
to limit XML manifest bytes. For SCORM, `parse_access_json` accepts
`options=ParserOptions(calculate_module_size=True)` to query a provider's
optional `total_size()`. Unknown size remains -1.

## Custom detectors, parsers and caching

Create a `ParserRegistry` per application configuration. Higher priorities run
first. The default SCORM detector has priority 100. Return `None` to decline.

```python
from elearnkit_parser import CachedFileAccess, ParserRegistry

registry = ParserRegistry()
token = registry.register_detector(
    "Vendor", 110, lambda files: "VENDOR" if files.file_exists("vendor.json") else None
)
registry.register_parser("VENDOR", parse_vendor_json)
cached = CachedFileAccess(provider)
result = registry.parse_json(cached)
registry.unregister_detector(token)
registry.unregister_parser("VENDOR")
```

Here `provider` implements `FileAccess` and `parse_vendor_json(files, options)`
returns the application's JSON string. The cache holds up to 128 entries and
16 MiB of body data by default. Inspect `cached.statistics` and call
`cached.clear_caches()` when the package changes.
