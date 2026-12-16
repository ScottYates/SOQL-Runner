"""Read the schema table a tool prints into a list of fields.

The tool's output is searched for a table rather than assumed to be one, so
anything it prints before or after the table is ignored. A row only counts
when it has the shape of the table: an API name, a type, a whole number for
the length, and True or False for the two flags.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

HEADER = ("api", "name", "type", "length", "required", "custom", "label")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_FLAGS = ("true", "false")


@dataclass(frozen=True)
class Field:
    """One row of the schema table."""

    api_name: str
    type: str
    length: int
    required: bool
    custom: bool
    label: str


def _is_header(line: str) -> bool:
    return tuple(word.lower() for word in line.split()) == HEADER


def _is_rule(line: str) -> bool:
    text = line.strip()
    return len(text) >= 3 and set(text) == {"-"}


def _parse_row(line: str) -> Field | None:
    """One field, or None when the line is not a row of the table."""
    parts = line.split(None, 5)
    if len(parts) < 5:
        return None
    name, kind, length, required, custom = parts[:5]
    if _NAME.match(name) is None:
        return None
    try:
        size = int(length)
    except ValueError:
        return None
    if required.lower() not in _FLAGS or custom.lower() not in _FLAGS:
        return None
    label = parts[5].strip() if len(parts) == 6 else ""
    return Field(
        api_name=name,
        type=kind,
        length=size,
        required=required.lower() == "true",
        custom=custom.lower() == "true",
        label=label,
    )


def parse_schema(lines: Iterable[str]) -> list[Field]:
    """The fields of the first schema table in the output.

    An empty list means no table was found, or the table had no rows that fit.
    """
    rows = [line.rstrip("\r\n") for line in lines]
    for index, line in enumerate(rows):
        if not _is_header(line):
            continue
        if index + 1 >= len(rows) or not _is_rule(rows[index + 1]):
            # A header with no rule under it is not the start of a table.
            continue
        fields = []
        for row in rows[index + 2 :]:
            field = _parse_row(row)
            if field is None:
                break
            fields.append(field)
        return fields
    return []
