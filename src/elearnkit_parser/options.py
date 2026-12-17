"""Per-parse options. Defaults preserve protocol 4 behavior."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ParserOptions:
    """Configure a single parse.

    max_manifest_size limits SCORM, cmi5 and xAPI manifest bytes.
    calculate_module_size requests the provider's byte count for SCORM metadata
    when using file access. Decoded files have no storage size.
    """
    max_manifest_size: int | None = None
    calculate_module_size: bool = False

    def __post_init__(self) -> None:
        limit = self.max_manifest_size
        if limit is not None and (type(limit) is not int or limit < 0):
            raise ValueError("max_manifest_size must be a nonnegative byte count")
