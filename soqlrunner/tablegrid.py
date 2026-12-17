"""The table the output view shows: every cell, the bar, the scrolling, the search.

Nothing here knows about a terminal or about keys. A grid is built from the
columns and rows of `jsontable.table_data`, keeps the whole value of every
cell, and draws at most 30 columns of it.
"""

from __future__ import annotations

from dataclasses import dataclass

# The widest a column is drawn, however long its name or its cells are.
MAX_WIDTH = 30
# Drawn in the last place of a cell that does not fit, in place of its text.
CUT_MARK = ">"
# What the dialog shows for a cell with nothing in it.
EMPTY_CELL = "(empty)"
# Drawn between two columns, and between the two halves of the rule.
SEPARATOR = " | "
RULE = "-+-"


@dataclass(frozen=True)
class CellMatch:
    """One hit: the cell it sits in and the span of the value that matched."""

    row: int
    column: int
    start: int
    end: int


@dataclass(frozen=True)
class GridPosition:
    """The rows and the columns on screen, counted from one."""

    first_row: int
    last_row: int
    rows: int
    first_column: int
    last_column: int
    columns: int


def fit(text: str, width: int) -> str:
    """text drawn in a column this wide: cut short with a mark, or padded."""
    if len(text) > width:
        return text[: max(width - 1, 0)] + CUT_MARK
    return text.ljust(width)


def wrap_text(text: str, width: int) -> list[str]:
    """text broken into lines of at most width, on spaces where it can be."""
    width = max(1, width)
    lines: list[str] = []
    for paragraph in text.split("\n"):
        current = ""
        for word in paragraph.split(" "):
            while len(word) > width:
                if current:
                    lines.append(current)
                    current = ""
                lines.append(word[:width])
                word = word[width:]
            if not current:
                current = word
            elif len(current) + 1 + len(word) <= width:
                current = f"{current} {word}"
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


class TableGrid:
    """The table: every cell in full, the bar, the scrolling and the search."""

    def __init__(self, columns: list[str], rows: list[list[str]]) -> None:
        self.columns = list(columns)
        self._rows = [list(row) for row in rows]
        self._widths: list[int] | None = None

    @property
    def row_count(self) -> int:
        """How many data rows the table holds."""
        return len(self._rows)

    @property
    def column_count(self) -> int:
        """How many columns the table holds."""
        return len(self.columns)

    def cell(self, row: int, column: int) -> str:
        """The whole value of a cell, however long it is."""
        return self._rows[row][column]

    def display_width(self, column: int) -> int:
        """How wide a column is drawn: its widest cell, capped at 30."""
        if self._widths is None:
            widths = []
            for index, name in enumerate(self.columns):
                widest = len(name)
                for row in self._rows:
                    widest = max(widest, len(row[index]))
                widths.append(min(widest, MAX_WIDTH))
            self._widths = widths
        return self._widths[column]

    def shown_cell(self, row: int, column: int) -> str:
        """A cell as it is drawn: padded to its column, or cut short with a mark."""
        return fit(self._rows[row][column], self.display_width(column))

    def shown_header(self, column: int) -> str:
        """A column name as it is drawn, cut short the same way as a cell."""
        return fit(self.columns[column], self.display_width(column))
