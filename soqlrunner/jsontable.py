"""Turn captured JSON into table lines.

Nothing here knows about a terminal, so the rules can be tested without one.
"""

from __future__ import annotations

import json


def table_lines(text: str) -> list[str] | None:
    """The table for a JSON list of objects, or None when text is not one.

    Columns are the top-level fields whose values are not objects or lists, in
    the order the first record lists them, so a Salesforce record's
    "attributes" block does not become a column. An object holding a "records"
    list is accepted as well.

    The first line holds the column names, the second is a rule, and then comes
    one line per record. Every line is padded to the same width.
    """
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if isinstance(data, dict):
        data = data.get("records")
    if not isinstance(data, list) or not data:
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
    widths = {name: len(name) for name in columns}
    cells = []
    for record in records:
        row = []
        for name in columns:
            value = record.get(name, "")
            cell = "" if value is None else str(value)
            row.append(cell)
            widths[name] = max(widths[name], len(cell))
        cells.append(row)
    lines = [" | ".join(name.ljust(widths[name]) for name in columns)]
    lines.append("-+-".join("-" * widths[name] for name in columns))
    for row in cells:
        lines.append(
            " | ".join(cell.ljust(widths[name]) for cell, name in zip(row, columns))
        )
    return lines
