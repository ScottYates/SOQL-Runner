"""Turn captured JSON into table lines.

Nothing here knows about a terminal, so the rules can be tested without one.
"""

from __future__ import annotations

import json
import re

# The output often holds other lines around the JSON, so the search for it
# starts at every "[" and "{" rather than at the first character.
_JSON_START = re.compile(r"[\[{]")


def _find_records(text: str):
    """The list of objects inside text, or None when there is not one.

    Every "[" and "{" is tried in turn and the first value that decodes to a
    list holding at least one object wins, so text before the JSON is ignored
    and text after it is left alone. A value that decodes is skipped whole, so
    an array of a thousand records is decoded once, not once per record.
    """
    decoder = json.JSONDecoder()
    position = 0
    while position < len(text):
        found = _JSON_START.search(text, position)
        if found is None:
            return None
        start = found.start()
        try:
            value, end = decoder.raw_decode(text, start)
        except (ValueError, RecursionError):
            position = start + 1
            continue
        position = end
        if isinstance(value, dict):
            value = value.get("records")
        if isinstance(value, list) and any(isinstance(item, dict) for item in value):
            return value
    return None


def table_data(text: str) -> tuple[list[str], list[list[str]]] | None:
    """The columns and the cell rows of the JSON list of objects inside text.

    Columns are the top-level fields whose values are not objects or lists, in
    the order the records list them, so a Salesforce record's "attributes"
    block does not become a column. An object holding a "records" list is
    accepted as well. A field missing from a record is an empty cell.

    Returns None when there is no table.
    """
    data = _find_records(text)
    if data is None:
        return None
    records = [item for item in data if isinstance(item, dict)]
    if not records:
        return None
    columns: list[str] = []
    for record in records:
        for key, value in record.items():
            if key in columns or isinstance(value, (dict, list)):
                continue
            columns.append(key)
    if not columns:
        return None
    rows = []
    for record in records:
        row = []
        for name in columns:
            value = record.get(name, "")
            row.append("" if value is None else str(value))
        rows.append(row)
    return columns, rows


def pad_table(columns: list[str], rows: list[list[str]]) -> list[str]:
    """The lines for the columns and cells: the names, a rule, then one per row.

    Every line is padded to the same width, so the columns line up.
    """
    widths = {name: len(name) for name in columns}
    for row in rows:
        for name, cell in zip(columns, row):
            widths[name] = max(widths[name], len(cell))
    lines = [" | ".join(name.ljust(widths[name]) for name in columns)]
    lines.append("-+-".join("-" * widths[name] for name in columns))
    for row in rows:
        lines.append(
            " | ".join(cell.ljust(widths[name]) for cell, name in zip(row, columns))
        )
    return lines


def table_lines(text: str) -> list[str] | None:
    """The table for the JSON list of objects inside text, or None.

    The first line holds the column names, the second is a rule, and then comes
    one line per record. Every line is padded to the same width.
    """
    data = table_data(text)
    if data is None:
        return None
    return pad_table(*data)
