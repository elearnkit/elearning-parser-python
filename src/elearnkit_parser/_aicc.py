"""AICC joins and prerequisite rules adapted from eLearnKit TypeScript (see NOTICE)."""

import csv
import re
from collections.abc import Mapping
from io import StringIO

from .models import AiccDetails, AiccPrerequisite, ModuleMetadata, ParseFailure, ParseResult, invalid


def _course(source: str, section_name: str = "[course]") -> tuple[dict[str, str], str]:
    course = {}
    description = []
    section = ""
    for raw in source.removeprefix("\ufeff").splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line.lower()
        elif section == "[course_description]":
            description.append(raw)
        elif section == section_name and "=" in line:
            key, value = line.split("=", 1)
            course[key.strip().lower()] = value.strip()
    return course, "\n".join(description).strip()


def _table(source: str, preserve_header: bool = False) -> list[dict[str, str]]:
    reader = csv.reader(StringIO(source.removeprefix("\ufeff")), strict=True)
    header = [field.strip() if preserve_header else field.strip().lower() for field in next(reader, [])]
    return [dict(zip(header, (value.strip() for value in row))) for row in reader if any(row)]


def _prerequisite(member: str, expression: str) -> AiccPrerequisite | None:
    """Convert the expression to postfix without evaluating learner state."""
    operators: list[str] = []
    output: list[str] = []
    optional: dict[str, None] = {}
    precedence = {"NOT": 3, "AND": 2, "OR": 1}
    symbols = {"!": "NOT", "&": "AND", "|": "OR"}
    expression = re.sub(r"\*(?=\s)", "", expression)
    expect_operand = True
    star = False
    for token in re.findall(r"[()!&|*]|[^\s()!&|*]+", expression):
        op = symbols.get(token) or token.upper()
        if star and (op in precedence or token in {"(", ")", "*"}):
            return None
        if token == "(" or op == "NOT":
            if not expect_operand:
                return None
            operators.append(op)
        elif token == ")":
            if expect_operand:
                return None
            while operators and operators[-1] != "(":
                output.append(operators.pop())
            if not operators:
                return None
            operators.pop()
        elif op in {"AND", "OR"}:
            if expect_operand:
                return None
            while operators and precedence.get(operators[-1], 0) >= precedence[op]:
                output.append(operators.pop())
            operators.append(op)
            expect_operand = True
        elif token == "*":
            if not expect_operand:
                return None
            star = True
        else:
            if not expect_operand:
                return None
            if star:
                optional[token] = None
                star = False
            output.append(token)
            expect_operand = False
    if not member or expect_operand or "(" in operators:
        return None
    output.extend(reversed(operators))
    return AiccPrerequisite(member, output, list(optional))


def parse_aicc(files: Mapping[str, str]) -> ParseResult | None:
    names = {path.lower(): path for path in files if "/" not in path}
    for path, manifest in sorted(names.items()):
        if not path.endswith(".crs"):
            continue
        tables = [path[:-4] + suffix for suffix in (".au", ".des", ".cst")]
        if not all(name in names for name in tables):
            continue
        course, fallback = _course(files[manifest])
        if not (title := course.get("course_title")):
            return invalid(manifest, "AICC_MISSING_TITLE")
        try:
            units, descriptions, structure = (_table(files[names[name]]) for name in tables)
            for suffix in (".pre", ".ort"):
                if (optional := names.get(path[:-4] + suffix)) is not None:
                    _table(files[optional])
        except csv.Error:
            return ParseFailure("PARSE")
        if not (identifier := course.get("course_id")) or not structure:
            return ParseFailure("PARSE")
        ids = [row.get("system_id", "") for row in units]
        unit_ids = set(ids)
        root = next((row for row in structure if row.get("block", "").upper() == "ROOT"),
                    structure[0])
        member = root.get("member")
        if not member or member not in unit_ids or not all(ids):
            return ParseFailure("PARSE")
        launch_unit = units[ids.index(member)]
        launch = launch_unit.get("file_name")
        if not launch:
            return invalid(manifest, "AICC_MISSING_LAUNCH_URL")
        # Java appends web_launch after the entire file name, including any fragment.
        params = launch_unit.get("web_launch")
        if params and params.strip():
            launch += ("&" if "?" in launch else "?") + params
        desc = next((row.get("description") for row in descriptions
                     if row.get("system_id") == member), None)
        rules = []
        for row in structure:
            if expression := row.get("prerequisites"):
                if row.get("member") not in unit_ids:
                    return ParseFailure("PARSE")
                rule = _prerequisite(row["member"], expression)
                if rule is None:
                    return ParseFailure("PARSE")
                rules.append(rule)
        return ModuleMetadata(
            module_type="AICC", edition="AICC", manifest_file=manifest,
            identifier=identifier, title=title, description=desc or fallback or None,
            xapi_enabled="xAPI.js" in files or "sendStatement.js" in files,
            launch_url=launch, multiple_launchable_units=len(ids) > 1,
            details=AiccDetails(ids, rules), version=course.get("version") or None,
        )
    return None
