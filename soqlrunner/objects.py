"""Read the objects table a tool prints into a list of objects.

The tool's output is searched for a table rather than assumed to be one, so
anything it prints before or after the table is ignored. A row only counts
when it has the shape of the table: an API name, a label, and True or False
for the five flags. The label sits between the name and the flags and may hold
spaces, so a row is read from both ends: the first word is the name, the last
five words are the flags, and what lies between them is the label.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

HEADER = (
    "api",
    "name",
    "label",
    "custom",
    "queryable",
    "createable",
    "updateable",
    "deletable",
)

# The names drawn above the columns of the objects list. They are the header
# words the parser requires of the tool, written the way the example tool
# writes them.
COLUMNS = (
    "API Name",
    "Label",
    "Custom",
    "Queryable",
    "Createable",
    "Updateable",
    "Deletable",
)
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_FLAGS = ("true", "false")
_ROW = re.compile(r"\s*(\S+)\s+(.*?)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s*\Z")


@dataclass(frozen=True)
class Object:
    """One row of the objects table."""

    api_name: str
    label: str
    custom: bool
    queryable: bool
    createable: bool
    updateable: bool
    deletable: bool


def _is_header(line: str) -> bool:
    return tuple(word.lower() for word in line.split()) == HEADER


def _is_rule(line: str) -> bool:
    text = line.strip()
    return len(text) >= 3 and set(text) == {"-"}


def _parse_row(line: str) -> Object | None:
    """One object, or None when the line is not a row of the table."""
    match = _ROW.match(line)
    if match is None:
        return None
    name, label, *flags = match.groups()
    if _NAME.match(name) is None:
        return None
    if any(flag.lower() not in _FLAGS for flag in flags):
        return None
    custom, queryable, createable, updateable, deletable = (
        flag.lower() == "true" for flag in flags
    )
    return Object(
        api_name=name,
        label=label,
        custom=custom,
        queryable=queryable,
        createable=createable,
        updateable=updateable,
        deletable=deletable,
    )


def parse_objects(lines: Iterable[str]) -> list[Object]:
    """The objects of the first objects table in the output.

    An empty list means no table was found, or the table had no rows that fit.
    """
    rows = [line.rstrip("\r\n") for line in lines]
    for index, line in enumerate(rows):
        if not _is_header(line):
            continue
        if index + 1 >= len(rows) or not _is_rule(rows[index + 1]):
            # A header with no rule under it is not the start of a table.
            continue
        objects = []
        for row in rows[index + 2 :]:
            item = _parse_row(row)
            if item is None:
                break
            objects.append(item)
        return objects
    return []


def object_table(objects: Iterable[Object]) -> tuple[list[str], list[list[str]]]:
    """The column names and the cell rows of these objects.

    The shape is the one `jsontable.table_data` returns, so a grid is built
    from it the same way: `TableGrid(*object_table(objects))`.
    """
    rows = [
        [
            item.api_name,
            item.label,
            str(item.custom),
            str(item.queryable),
            str(item.createable),
            str(item.updateable),
            str(item.deletable),
        ]
        for item in objects
    ]
    return list(COLUMNS), rows
