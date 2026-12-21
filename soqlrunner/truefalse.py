"""The rules for a true/false column: what a cell reads as, and the cycle.

Nothing here knows about a terminal or about keys. A cell is text, because
jsontable turns every value into text with str(), so a JSON boolean reaches
the table as True or False.
"""

from __future__ import annotations

from collections.abc import Iterable

# The two values a filter can ask for. A column with no filter asks for both.
TRUE = "true"
FALSE = "false"


def cell_value(cell: str) -> str | None:
    """'true' or 'false' for a cell that reads as one, None for anything else.

    The case and the spaces around the value do not matter. An empty cell,
    and a cell holding anything else, read as None.
    """
    text = cell.strip().casefold()
    if text == TRUE:
        return TRUE
    if text == FALSE:
        return FALSE
    return None


def column_is_boolean(cells: Iterable[str]) -> bool:
    """Whether a column of these cells is a true/false column.

    Every cell that is not empty has to read true or false. Empty cells are
    allowed, and a column of nothing but empty cells is not one.
    """
    seen = False
    for cell in cells:
        if not cell.strip():
            continue
        if cell_value(cell) is None:
            return False
        seen = True
    return seen


def next_filter(current: str | None) -> str | None:
    """The next state of a column's filter: both, true, false, then both."""
    if current is None:
        return TRUE
    if current == TRUE:
        return FALSE
    return None
