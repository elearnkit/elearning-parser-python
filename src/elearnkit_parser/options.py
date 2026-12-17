"""Per-parse options. Defaults preserve protocol 4 behavior."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ParserOptions:
    """Limit manifest bytes with max_manifest_size and request size with calculate_module_size."""
    max_manifest_size: int | None = None
    calculate_module_size: bool = False

    def __post_init__(self) -> None:
        limit = self.max_manifest_size
        if limit is not None and (type(limit) is not int or limit < 0):
            raise ValueError("max_manifest_size must be a nonnegative byte count")
