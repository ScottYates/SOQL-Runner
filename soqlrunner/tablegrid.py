"""The table the output view shows: every cell, the bar, the scrolling, the search.

Nothing here knows about a terminal or about keys. A grid is built from the
columns and rows of `jsontable.table_data`, keeps the whole value of every
cell, and draws at most 30 columns of it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from prompt_toolkit.formatted_text import StyleAndTextTuples

from .output import compile_needle
from .truefalse import cell_value, column_is_boolean, next_filter

# The widest a column is drawn, however long its name or its cells are.
MAX_WIDTH = 30
# The narrowest a column can be made by hand.
MIN_WIDTH = 1
# Drawn in the last place of a cell that does not fit, in place of its text.
CUT_MARK = ">"
# What the dialog shows for a cell with nothing in it.
EMPTY_CELL = "(empty)"
# Drawn between two columns, and between the two halves of the rule.
SEPARATOR = " | "
RULE = "-+-"
# Drawn after the name of the column sorted by, in its header.
SORT_ASCENDING = "▲"
SORT_DESCENDING = "▼"
# A cell that reads as a plain number: an optional sign, digits, and an
# optional decimal part. Nothing else counts, so "1,234" and "$5" are text.
_NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?\Z")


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


def _sort_key(value: str) -> tuple[int, float | str]:
    """How a cell compares: a plain number as a number, anything else as text."""
    text = value.strip()
    if _NUMBER.match(text):
        return (0, float(text))
    return (1, text.casefold())


def describe_sort(state: tuple[str | None, bool]) -> str:
    """'sorted Name asc' for a sort state, or '' when no sort is on."""
    name, descending = state
    if name is None:
        return ""
    return f"sorted {name} {'desc' if descending else 'asc'}"


def _cell_fragments(
    value: str,
    matches: list[CellMatch],
    current: CellMatch | None,
    width: int,
) -> StyleAndTextTuples:
    """One cell of at most width, its matches marked and the current one reversed.

    A match that starts past the drawn width is left out: the cell shows the
    start of its value, and the whole value is in the dialog.
    """
    shown = fit(value, width)
    fragments: StyleAndTextTuples = []
    position = 0
    for match in sorted(matches, key=lambda match: match.start):
        if match.start >= width or match.start < position:
            continue
        end = min(match.end, width)
        if match.start > position:
            fragments.append(("", shown[position : match.start]))
        style = "class:reverse" if match is current else "class:match"
        fragments.append((style, shown[match.start : end]))
        position = end
    if position < len(shown):
        fragments.append(("", shown[position:]))
    return fragments


class TableGrid:
    """The table: every cell in full, the bar, the scrolling and the search."""

    def __init__(self, columns: list[str], rows: list[list[str]]) -> None:
        self.columns = list(columns)
        self._rows = [list(row) for row in rows]
        self._widths: list[int] | None = None
        self._widths_for: tuple[int, bool] = (-1, False)
        # The pane's width is only known once the table has been drawn.
        self._drawn = False
        # The widths set by hand, by column name. The mapping is the one the
        # owner handed in, so every change made here is seen by the owner too,
        # and a width for a column this grid does not hold is left alone.
        self._manual: dict[str, int] = {}
        self.needle = ""
        self.match_case = False
        self.use_regex = False
        self.hide_non_matching = False
        # Whether the search looks at every column or only the bar's.
        self.all_columns = False
        # The columns the search looks at besides the bar's, and the column
        # the run of marked columns is measured from.
        self.marked: set[int] = set()
        self._anchor = 0
        self.error = ""
        # The true/false filters, by column name. The mapping is the one the
        # owner handed in, so every change made here is seen by the owner too.
        self.filters: dict[str, str] = {}
        # Whether only the rows with a non-ASCII character in a value show.
        self.non_ascii_only = False
        # Which columns are true/false ones, worked out once.
        self._boolean: list[bool] | None = None
        # The first row and the first column drawn. The pane's size is known
        # only once it has been drawn.
        self.top = 0
        self.left = 0
        self.height = 1
        self.width = 1
        # The bar: a position among the rows shown, and a column.
        self.row_index = 0
        self.column_index = 0
        # Filled in by the search in Task 4.
        self._matches: list[CellMatch] = []
        self._by_cell: dict[tuple[int, int], list[CellMatch]] = {}
        self._current = -1
        self._shown: list[int] | None = None
        # The sort: the column sorted by, or None, and whether it is descending.
        self._sort_column: int | None = None
        self._sort_descending = False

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

    def natural_width(self, column: int) -> int:
        """How wide a column would be if nothing were capped."""
        widest = len(self.columns[column])
        for row in self._rows:
            widest = max(widest, len(row[column]))
        return widest

    def _widths_now(self) -> list[int]:
        """The width every column is drawn at.

        A column starts at its natural width capped at MAX_WIDTH, and a column
        with a width set by hand is drawn at that instead. Then, from the left,
        a column whose natural width is larger is widened to it for as long as
        the whole table, the gaps included, still fits the pane. A column that
        would push the total past the pane keeps the cap, and the pass carries
        on with the columns after it.
        """
        key = (self.width, self._drawn)
        if self._widths is None or self._widths_for != key:
            natural = [
                self.natural_width(index) for index in range(self.column_count)
            ]
            widths = [
                self._drawn_width(self._manual[name])
                if name in self._manual
                else min(natural[index], MAX_WIDTH)
                for index, name in enumerate(self.columns)
            ]
            total = sum(widths) + len(SEPARATOR) * max(self.column_count - 1, 0)
            for index, name in enumerate(self.columns):
                if name in self._manual:
                    continue
                extra = natural[index] - widths[index]
                if extra > 0 and total + extra <= self.width:
                    widths[index] = natural[index]
                    total += extra
            self._widths = widths
            self._widths_for = key
        return self._widths

    def _drawn_width(self, manual: int) -> int:
        """A width set by hand, as it is drawn: never wider than the pane."""
        if not self._drawn:
            return manual
        return min(max(manual, MIN_WIDTH), max(self.width, MIN_WIDTH))

    def display_width(self, column: int) -> int:
        """How wide a column is drawn."""
        return self._widths_now()[column]

    def shown_cell(self, row: int, column: int) -> str:
        """A cell as it is drawn: padded to its column, or cut short with a mark."""
        return fit(self._rows[row][column], self.display_width(column))

    def shown_header(self, column: int) -> str:
        """A column name as it is drawn, cut short the same way as a cell.

        The column sorted by carries its direction after the name, inside the
        width the column already has, so the mark is always there to be seen.
        """
        width = self.display_width(column)
        name = self.columns[column]
        if self._sort_column != column:
            return fit(name, width)
        mark = SORT_DESCENDING if self._sort_descending else SORT_ASCENDING
        if width < 3:
            return mark.ljust(width)
        return fit(name, width - 2) + " " + mark

    def shown_rows(self) -> list[int]:
        """The data rows the pane shows: all of them, or the ones that match.

        A row has to pass the search when the search hides the rest, and then
        every true/false filter. What is left is ordered by the sort when one
        is on. The list is built once per change and handed out again, so
        treat it as read-only.
        """
        if self._shown is None:
            rows = list(range(self.row_count))
            if self.needle and self.hide_non_matching:
                matched = {match.row for match in self._matches}
                rows = [index for index in rows if index in matched]
            for name, state in self.filters.items():
                if name not in self.columns:
                    continue
                column = self.columns.index(name)
                rows = [
                    index
                    for index in rows
                    if cell_value(self._rows[index][column]) == state
                ]
            if self.non_ascii_only:
                rows = [
                    index
                    for index in rows
                    if any(not value.isascii() for value in self._rows[index])
                ]
            self._shown = self._ordered(rows)
        return self._shown

    def _ordered(self, rows: list[int]) -> list[int]:
        """The rows in the order they are shown: sorted, or as they came.

        Blank cells sit above everything else, whichever way the sort runs;
        rows whose values compare equal keep the order they came in.
        """
        if self._sort_column is None:
            return rows
        column = self._sort_column
        blank = [row for row in rows if not self._rows[row][column].strip()]
        rest = [row for row in rows if self._rows[row][column].strip()]
        return blank + sorted(
            rest,
            key=lambda row: _sort_key(self._rows[row][column]),
            reverse=self._sort_descending,
        )

    def set_filters(self, filters: dict[str, str]) -> None:
        """Take the true/false filters, by column name.

        The mapping itself is kept rather than copied, so whoever owns it sees
        every change made here.
        """
        self.filters = filters
        self._shown = None

    def boolean_columns(self) -> list[bool]:
        """For every column, whether it is a true/false column."""
        if self._boolean is None:
            self._boolean = [
                column_is_boolean(
                    self._rows[row][column] for row in range(self.row_count)
                )
                for column in range(self.column_count)
            ]
        return self._boolean

    def column_is_boolean(self, column: int) -> bool:
        """Whether a column holds nothing but true, false and empty cells."""
        if not self.columns:
            return False
        return self.boolean_columns()[column]

    def cycle_filter(self) -> tuple[bool, str | None]:
        """Put the column under the bar on its next filter: both, true, false.

        Returns whether the column is a true/false one, and the state it is on
        now: 'true', 'false', or None when the filter is off.
        """
        if not self.columns or not self.column_is_boolean(self.column_index):
            return (False, None)
        name = self.columns[self.column_index]
        state = next_filter(self.filters.get(name))
        if state is None:
            self.filters.pop(name, None)
        else:
            self.filters[name] = state
        self._after_filter_change()
        return (True, state)

    def clear_filters(self) -> bool:
        """Take every filter off; False when there was none to take off."""
        if not self.filters:
            return False
        self.filters.clear()
        self._after_filter_change()
        return True

    def set_non_ascii_only(self, on: bool) -> None:
        """Show only the rows with a non-ASCII character in a value, or all.

        Only the values are looked at, never a column name. The bar stays on
        the record it was on when that record survives, and is kept inside
        the rows left when it does not.
        """
        row = self._bar_row()
        self.non_ascii_only = on
        self._shown = None
        shown = self.shown_rows()
        if row is not None and row in shown:
            self.row_index = shown.index(row)
        self._clamp()
        self.reveal()

    def toggle_non_ascii(self) -> bool:
        """Flip the filter and say whether it is on now."""
        self.set_non_ascii_only(not self.non_ascii_only)
        return self.non_ascii_only

    def prune_filters(self) -> bool:
        """Drop the filters whose column has gone or is no longer true/false."""
        keep = {
            name: state
            for name, state in self.filters.items()
            if name in self.columns
            and self.column_is_boolean(self.columns.index(name))
        }
        if len(keep) == len(self.filters):
            return False
        self.filters.clear()
        self.filters.update(keep)
        self._after_filter_change()
        return True

    def _bar_row(self) -> int | None:
        """The data row the bar is on, or None when nothing is shown."""
        shown = self.shown_rows()
        if 0 <= self.row_index < len(shown):
            return shown[self.row_index]
        return None

    def set_sort(self, name: str | None, descending: bool = False) -> None:
        """Sort by a column, by name; None takes the sort off.

        A name this grid does not hold takes the sort off as well.
        """
        row = self._bar_row()
        if name is None or name not in self.columns:
            self._sort_column = None
            self._sort_descending = False
        else:
            self._sort_column = self.columns.index(name)
            self._sort_descending = bool(descending)
        self._after_sort_change(row)

    def sort_state(self) -> tuple[str | None, bool]:
        """The column sorted by and whether it is descending."""
        if self._sort_column is None:
            return (None, False)
        return (self.columns[self._sort_column], self._sort_descending)

    def cycle_sort(self) -> tuple[str | None, bool]:
        """Put the column under the bar on its next sort.

        The cycle is ascending, descending, unsorted; a column that is not
        the one sorted by starts at ascending. Returns the column sorted by
        and whether it is descending, with None when the sort is off.
        """
        if not self.columns:
            return self.sort_state()
        # Remembered before the sort changes, so the bar follows the record
        # it is on rather than the place it sits at.
        row = self._bar_row()
        column = self.column_index
        if self._sort_column != column:
            self._sort_column = column
            self._sort_descending = False
        elif not self._sort_descending:
            self._sort_descending = True
        else:
            self._sort_column = None
            self._sort_descending = False
        self._after_sort_change(row)
        return self.sort_state()

    def _after_sort_change(self, row: int | None) -> None:
        """Reorder the rows shown, with the bar on the record it was on."""
        self._shown = None
        shown = self.shown_rows()
        if row is not None and row in shown:
            self.row_index = shown.index(row)
        self._clamp()
        self.reveal()

    def _after_filter_change(self) -> None:
        """Show the rows the filters leave, with the bar inside them."""
        self._shown = None
        self._clamp()
        self.reveal()

    def has_selection(self) -> bool:
        """Whether there is a cell for the bar to sit on."""
        return bool(self.shown_rows()) and bool(self.columns)

    def _room(self) -> int:
        """How many data rows the pane holds; the header and rule take two."""
        return max(1, self.height - 2)

    def _span_from(self, left: int) -> tuple[int, int]:
        """The first and the last column drawn when the pane starts at left.

        The first column is always drawn, even when it is wider than the pane,
        so there is always something to look at.
        """
        if not self.columns:
            return (0, -1)
        room = max(1, self.width)
        first = min(max(left, 0), self.column_count - 1)
        used = self.display_width(first)
        last = first
        while last + 1 < self.column_count:
            extra = len(SEPARATOR) + self.display_width(last + 1)
            if used + extra > room:
                break
            used += extra
            last += 1
        return (first, last)

    def _column_span(self) -> tuple[int, int]:
        """The first and the last column drawn right now."""
        return self._span_from(self.left)

    def _clamp(self) -> None:
        """Keep the bar and the scroll inside what the table holds."""
        shown = self.shown_rows()
        self.row_index = min(max(self.row_index, 0), max(len(shown) - 1, 0))
        self.column_index = min(
            max(self.column_index, 0), max(self.column_count - 1, 0)
        )
        self.top = min(max(self.top, 0), max(len(shown) - self._room(), 0))
        self.left = min(max(self.left, 0), max(self.column_count - 1, 0))

    def reveal(self) -> None:
        """Scroll just far enough to show the whole selected cell."""
        shown = self.shown_rows()
        room = self._room()
        most = max(len(shown) - room, 0)
        self.top = min(max(self.top, 0), most)
        if self.row_index < self.top:
            self.top = self.row_index
        elif self.row_index >= self.top + room:
            self.top = self.row_index - room + 1
        first, last = self._column_span()
        if self.column_index < first:
            self.left = self.column_index
        elif self.column_index > last:
            left = self.left
            while left < self.column_index:
                left += 1
                if self._span_from(left)[1] >= self.column_index:
                    break
            self.left = left

    def move_row(self, step: int) -> None:
        """Move the bar down or up the rows shown; it stops at both ends."""
        shown = self.shown_rows()
        if not shown:
            return
        self.row_index = min(max(self.row_index + step, 0), len(shown) - 1)
        self.reveal()

    def move_column(self, step: int) -> None:
        """Move the bar left or right; it stops at both ends."""
        if not self.columns:
            return
        row = self._bar_row()
        self.column_index = min(
            max(self.column_index + step, 0), self.column_count - 1
        )
        self.marked = set()
        self._anchor = self.column_index
        self._after_column_change(row)

    def jump_row(self, last: bool) -> None:
        """Put the bar on the first or the last row shown, column unchanged."""
        shown = self.shown_rows()
        if not shown:
            return
        self.row_index = len(shown) - 1 if last else 0
        self.reveal()

    def page_row(self, direction: int) -> None:
        """Move the bar a screen of rows down or up."""
        self.move_row(direction * self._room())

    def jump_column(self, last: bool) -> None:
        """Put the bar on the first or the last column of the current row."""
        if not self.columns:
            return
        row = self._bar_row()
        self.column_index = self.column_count - 1 if last else 0
        self.marked = set()
        self._anchor = self.column_index
        self._after_column_change(row)

    def scope(self) -> list[int]:
        """The columns the search looks at, in column order."""
        if self.all_columns:
            return list(range(self.column_count))
        return sorted(self.marked | {self.column_index})

    def extend_column(self, step: int) -> None:
        """Shift+Left / Shift+Right: move the bar and mark the run from the anchor.

        The run grows going out from the anchor and shrinks coming back to it.
        """
        if not self.columns:
            return
        row = self._bar_row()
        self.column_index = min(
            max(self.column_index + step, 0), self.column_count - 1
        )
        low, high = sorted((self._anchor, self.column_index))
        self.marked = set(range(low, high + 1))
        self._after_column_change(row)

    def toggle_column(self, column: int) -> None:
        """Ctrl+click: add a column to the marked ones, or take it out.

        The bar's own column is always searched, so it cannot be taken out.
        """
        if not 0 <= column < self.column_count or column == self.column_index:
            return
        row = self._bar_row()
        if column in self.marked:
            self.marked.discard(column)
        else:
            self.marked.add(column)
        self._after_column_change(row)

    def select_cell(self, column: int, position: int | None = None) -> None:
        """A plain click: put the bar on a drawn cell, or on a column alone.

        `position` is the place among the rows shown; None leaves the row
        where it is. The marks are cleared and the column becomes the anchor,
        the way a plain move does.
        """
        if not 0 <= column < self.column_count:
            return
        row = self._bar_row()
        if position is not None:
            shown = self.shown_rows()
            if 0 <= position < len(shown):
                row = shown[position]
        self.column_index = column
        self.marked = set()
        self._anchor = column
        self._after_column_change(row)

    def column_at(self, x: int) -> int | None:
        """The drawn column under pane column x, or None outside them."""
        first, last = self._column_span()
        place = 0
        for column in range(first, last + 1):
            width = self.display_width(column)
            if place <= x < place + width:
                return column
            place += width + len(SEPARATOR)
        return None

    def row_at(self, y: int) -> int | None:
        """The place among the rows shown under pane line y.

        None for the header, the rule, and any line past the last row drawn.
        """
        if y < 2:
            return None
        shown = self.shown_rows()
        position = self.top + (y - 2)
        if position >= min(self.top + self._room(), len(shown)):
            return None
        return position

    def set_marks(self, marked: set[int], anchor: int) -> None:
        """Take the marked columns and the anchor from whoever owns them."""
        self.marked = {
            column for column in marked if 0 <= column < self.column_count
        }
        self._anchor = min(max(anchor, 0), max(self.column_count - 1, 0))

    def copy_marks(self, other: "TableGrid") -> None:
        """Take the marked columns and the anchor of another grid, by name."""
        names = {
            other.columns[column]
            for column in other.marked
            if 0 <= column < len(other.columns)
        }
        anchor = (
            other.columns[other._anchor]
            if 0 <= other._anchor < len(other.columns)
            else None
        )
        self.set_marks(
            {index for index, name in enumerate(self.columns) if name in names},
            self.columns.index(anchor) if anchor in self.columns else self.column_index,
        )

    def _after_column_change(self, row: int | None) -> None:
        """Search the new column, with the bar on the record it was on."""
        if self.needle and not self.all_columns:
            self._find(compile_needle(self.needle, self.match_case, self.use_regex))
        self._shown = None
        shown = self.shown_rows()
        if row is not None and row in shown:
            self.row_index = shown.index(row)
        self._clamp()
        self._current = self._match_at_or_after(row)
        self.reveal()

    def _match_at_or_after(self, row: int | None) -> int:
        """The first match at or after a data row, wrapping; -1 with none."""
        if not self._matches:
            return -1
        if row is None:
            return 0
        for index, match in enumerate(self._matches):
            if match.row >= row:
                return index
        return 0

    def set_widths(self, widths: dict[str, int]) -> None:
        """Take the widths set by hand, by column name.

        The mapping itself is kept rather than copied, so whoever owns it sees
        every change made here.
        """
        self._manual = widths
        self._widths = None

    def manual_widths(self) -> dict[str, int]:
        """The widths set by hand, by column name."""
        return self._manual

    def grow_column(self) -> None:
        """Make the column under the bar one wider, up to the width of the pane."""
        if not self.columns or not self._drawn:
            return
        widest = max(self.width, MIN_WIDTH)
        self._set_manual(min(self.display_width(self.column_index) + 1, widest))

    def shrink_column(self) -> None:
        """Make the column under the bar one narrower, down to one."""
        if not self.columns or not self._drawn:
            return
        self._set_manual(max(self.display_width(self.column_index) - 1, MIN_WIDTH))

    def reset_column(self) -> None:
        """Put the column under the bar back to its automatic width."""
        if not self.columns:
            return
        self._manual.pop(self.columns[self.column_index], None)
        self._widths = None
        self.reveal()

    def _set_manual(self, width: int) -> None:
        self._manual[self.columns[self.column_index]] = width
        self._widths = None
        self.reveal()

    def rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        """The rows to draw for a pane of this size: header, rule, then data.

        The size is only known here, so it is kept for the keys that move by a
        page and for the scrolling.
        """
        self.height = max(1, height)
        self.width = max(1, width)
        self._drawn = True
        self._clamp()
        first, last = self._column_span()
        header: StyleAndTextTuples = []
        rule: StyleAndTextTuples = []
        for column in range(first, last + 1):
            if header:
                # The whole header row is bold, the gap between two names
                # included.
                header.append(("class:table.header", SEPARATOR))
                rule.append(("", RULE))
            style = "class:table.header"
            if column == self.column_index:
                style += " class:cell.selected"
            elif column in self.marked:
                style += " class:cell.marked"
            header.append((style, self.shown_header(column)))
            rule.append(("", "-" * self.display_width(column)))
        out = [header, rule]
        shown = self.shown_rows()
        room = self._room()
        for position in range(self.top, min(self.top + room, len(shown))):
            out.append(self._row_fragments(shown[position], position, first, last))
        return out

    def _row_fragments(
        self, row: int, position: int, first: int, last: int
    ) -> StyleAndTextTuples:
        """One data row: its cells, with the selected one reversed."""
        fragments: StyleAndTextTuples = []
        current = self._matches[self._current] if self._current >= 0 else None
        for column in range(first, last + 1):
            if fragments:
                fragments.append(("", SEPARATOR))
            cell = _cell_fragments(
                self._rows[row][column],
                self._by_cell.get((row, column), []),
                current,
                self.display_width(column),
            )
            if position == self.row_index and column == self.column_index:
                cell = [
                    (f"{style} class:cell.selected".strip(), text)
                    for style, text in cell
                ]
            fragments.extend(cell)
        return fragments

    def position(self) -> GridPosition:
        """The rows and the columns on screen, counted from one."""
        shown = self.shown_rows()
        room = self._room()
        top = min(max(self.top, 0), max(len(shown) - room, 0))
        first, last = self._column_span()
        return GridPosition(
            first_row=top + 1 if shown else 0,
            last_row=min(top + room, len(shown)),
            rows=len(shown),
            first_column=first + 1 if self.columns else 0,
            last_column=last + 1 if self.columns else 0,
            columns=self.column_count,
        )

    def set_search(
        self,
        needle: str,
        match_case: bool,
        use_regex: bool,
        hide_non_matching: bool,
        all_columns: bool,
    ) -> str | None:
        """Apply a search over the whole value of the cells in scope.

        The scope is the marked columns together with the one the bar is on,
        or every column when all_columns is set. Returns the pattern's error
        text and changes
        nothing when the pattern cannot be used, and None when the search was
        applied. A new search puts the bar on the first match, and leaves it
        where it is when nothing matches.
        """
        try:
            pattern = compile_needle(needle, match_case, use_regex)
        except re.error as exc:
            return str(exc)
        self.needle = needle
        self.match_case = match_case
        self.use_regex = use_regex
        self.hide_non_matching = hide_non_matching
        self.all_columns = all_columns
        self._find(pattern)
        self._current = 0 if self._matches else -1
        if self._matches:
            self._land_on(self._matches[0])
        else:
            self._clamp()
            self.reveal()
        return None

    def _find(self, pattern: re.Pattern | None) -> None:
        """Fill the matches from a pattern, over the columns in scope."""
        self._shown = None
        self._matches = []
        self._by_cell = {}
        if pattern is None:
            return
        columns = self.scope()
        for row in range(self.row_count):
            for column in columns:
                for found in pattern.finditer(self._rows[row][column]):
                    match = CellMatch(row, column, found.start(), found.end())
                    self._matches.append(match)
                    self._by_cell.setdefault((row, column), []).append(match)

    def match_count(self) -> int:
        """How many matches the search has."""
        return len(self._matches)

    def _land_on(self, match: CellMatch) -> None:
        """Put the bar on the cell a match sits in."""
        shown = self.shown_rows()
        self.column_index = match.column
        self.row_index = shown.index(match.row) if match.row in shown else 0
        self.reveal()

    def next_match(self) -> None:
        """Move to the next match, wrapping at the end."""
        self._step_match(1)

    def previous_match(self) -> None:
        """Move to the previous match, wrapping at the start."""
        self._step_match(-1)

    def _step_match(self, step: int) -> None:
        if not self._matches:
            return
        if self._current < 0:
            self._current = 0 if step > 0 else len(self._matches) - 1
        else:
            self._current = (self._current + step) % len(self._matches)
        self._land_on(self._matches[self._current])

    def inherit(self, other: "TableGrid") -> None:
        """Take over the search, its scope and the bar of an earlier grid.

        The rows and the columns can differ, so the bar is clamped to what
        this grid holds.
        """
        self.column_index = min(other.column_index, max(self.column_count - 1, 0))
        self.copy_marks(other)
        self.set_search(
            other.needle,
            other.match_case,
            other.use_regex,
            other.hide_non_matching,
            other.all_columns,
        )
        shown = self.shown_rows()
        self.row_index = min(other.row_index, max(len(shown) - 1, 0))
        self.top = other.top
        self.left = other.left
        self.reveal()

    def csv_rows(self) -> list[list[str]]:
        """The full values of the rows the pane is showing."""
        return [list(self._rows[row]) for row in self.shown_rows()]

    def selected_value(self) -> str:
        """The whole value of the cell the bar is on, or '(empty)'."""
        if not self.has_selection():
            return EMPTY_CELL
        value = self._rows[self.shown_rows()[self.row_index]][self.column_index]
        return value if value else EMPTY_CELL

    def selected_title(self) -> str:
        """'Name    row 3 of 40    128 characters' for the cell the bar is on."""
        if not self.has_selection():
            return ""
        row = self.shown_rows()[self.row_index]
        value = self._rows[row][self.column_index]
        return (
            f"{self.columns[self.column_index]}    "
            f"row {row + 1} of {self.row_count}    "
            f"{len(value)} characters"
        )
