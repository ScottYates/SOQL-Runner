"""The output view: what the pane shows, where it is scrolled to, and the search.

This holds the state a person would call "where I am in the output". It knows
nothing about keys or widgets; tui.py wires those to the methods here.
"""

from __future__ import annotations

import csv
import time
from dataclasses import dataclass
from pathlib import Path

from prompt_toolkit.formatted_text import StyleAndTextTuples

from .jsonformat import formatted_lines
from .jsontable import table_data
from .output import Match, OutputBuffer
from .tablegrid import TableGrid, describe_sort

@dataclass(frozen=True)
class Position:
    """Where the pane is: the rows on screen and, in the table, the columns.

    first, last and total count the rows that scroll. percent is the last row
    over the total, the way vim shows it, and where is "top", "bottom",
    "following" or "". The columns are counted from one and are all zero in
    the text view.
    """

    first: int
    last: int
    total: int
    percent: int
    where: str
    first_column: int = 0
    last_column: int = 0
    columns: int = 0


def _line_fragments(
    text: str, matches: list[Match], current: Match | None
) -> StyleAndTextTuples:
    """One output line, with its matches marked and the current one reversed."""
    spans = []
    for match in matches:
        style = "class:reverse" if match == current else "class:match"
        spans.append((match.start, match.end, style))
    spans.sort()
    fragments: StyleAndTextTuples = []
    position = 0
    for start, end, style in spans:
        if start < position:
            continue
        if start > position:
            fragments.append(("", text[position:start]))
        fragments.append((style, text[start:end]))
        position = end
    if position < len(text):
        fragments.append(("", text[position:]))
    return fragments


class OutputView:
    """The state of the full-screen output view."""

    def __init__(self, buffer: OutputBuffer | None = None) -> None:
        self.buffer = buffer if buffer is not None else OutputBuffer()
        self.grid: TableGrid | None = None
        self.table = False
        # Whether the text view draws the output laid out instead of as it came.
        self.formatted = False
        self._formatted: OutputBuffer | None = None
        self.needle = ""
        self.match_case = False
        self.use_regex = False
        self.hide_non_matching = False
        # Whether the search looks at every column or only the bar's.
        self.search_all_columns = False
        # Whether only the rows with a non-ASCII character in a value show.
        self.non_ascii_only = False
        self.top = 0
        self.follow = True
        self.height = 1
        self.width = 1
        self.error = ""
        # The widths set by hand, by column name. Every grid built here is
        # handed this mapping, so a rebuild keeps them.
        self.widths: dict[str, int] = {}
        # The true/false filters, by column name. Every grid built here is
        # handed this mapping, so a rebuild keeps them.
        self.filters: dict[str, str] = {}
        # The sort, by column name. Every grid built here is handed it, so a
        # rebuild keeps it.
        self.sort_column: str | None = None
        self.sort_descending = False
        self.message = ""

    @property
    def active(self) -> OutputBuffer:
        """The captured text; while the table is on the grid draws instead."""
        return self.buffer

    @property
    def text(self) -> OutputBuffer:
        """The buffer the text view draws: the laid-out one while formatted."""
        if not self.formatted:
            return self.buffer
        if self._formatted is None:
            buffer = OutputBuffer()
            buffer.append_lines(formatted_lines(self.buffer.lines()))
            buffer.set_filter(
                self.needle, self.match_case, self.use_regex, self.hide_non_matching
            )
            self._formatted = buffer
        return self._formatted

    def view_name(self) -> str:
        """Which of the three views is on: raw, formatted or table."""
        if self.table:
            return "table"
        return "formatted" if self.formatted else "raw"

    def toggle_view(self) -> None:
        """F5: the raw text, then the same text laid out, then the table."""
        if self.table:
            # The table is the last stop, so the cycle starts again.
            self.table = False
            self.grid = None
            self.formatted = False
            self.apply_search(self.needle)
            return
        if not self.formatted:
            self.formatted = True
            self._formatted = None
            self.apply_search(self.needle)
            return
        self.formatted = False
        if not self._rebuild_table():
            self.message = "not a JSON list of records"
            return
        self.message = ""

    def append_lines(self, lines: list[str]) -> None:
        self.buffer.append_lines(lines)
        if self.formatted:
            # The laid-out text is built from the whole capture, so it is
            # thrown away here and made again on the next draw.
            self._formatted = None
        if self.table:
            self._rebuild_table()

    def toggle_table(self) -> None:
        """Switch between the captured text and a table built from it."""
        if self.table:
            self.table = False
            self.grid = None
            self.apply_search(self.needle)
            return
        if not self._rebuild_table():
            self.message = "not a JSON list of records"

    def _rebuild_table(self) -> bool:
        """Rebuild the table from the captured text; False when there is none."""
        data = table_data("\n".join(self.buffer.lines()))
        if data is None:
            self.table = False
            self.grid = None
            self.apply_search(self.needle)
            return False
        grid = TableGrid(*data)
        grid.set_widths(self.widths)
        grid.set_filters(self.filters)
        if self.sort_column is not None and self.sort_column not in grid.columns:
            # A sort whose column has gone cannot be kept.
            self.sort_column = None
            self.sort_descending = False
        grid.set_sort(self.sort_column, self.sort_descending)
        if self.grid is not None:
            # More output arrived while the table was on, so the bar and the
            # search carry over to the new grid.
            grid.inherit(self.grid)
        else:
            grid.set_search(
                self.needle,
                self.match_case,
                self.use_regex,
                self.hide_non_matching,
                self.search_all_columns,
            )
        grid.set_non_ascii_only(self.non_ascii_only)
        # A filter whose column has gone, or is no longer a true/false one,
        # cannot be kept.
        grid.prune_filters()
        self.grid = grid
        self.table = True
        return True

    def _room(self) -> int:
        """How many rows the pane holds."""
        return max(1, self.height)

    def rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        """The rows to draw for a pane of this size.

        The height is only known here, so the pane's own height is recorded
        for the scrolling methods, and following the tail is applied here.
        While the table is on, the grid draws the rows instead.
        """
        self.height = height
        self.width = width
        if self.table and self.grid is not None:
            return self.grid.rows(height, width)
        text = self.text
        scrolling = text.visible_rows()
        room = self._room()
        most = max(0, len(scrolling) - room)
        if self.follow:
            self.top = most
        self.top = min(max(self.top, 0), most)
        by_line = text.matches_by_line()
        current = text.current()
        rows: list[StyleAndTextTuples] = []
        for row in range(self.top, min(self.top + room, len(scrolling))):
            line_index, text = scrolling[row]
            rows.append(_line_fragments(text, by_line.get(line_index, []), current))
        return rows

    def apply_search(self, needle: str) -> None:
        """Run the search for this needle with the current flags."""
        self.needle = needle
        self.message = ""
        if self.table and self.grid is not None:
            error = self.grid.set_search(
                needle,
                self.match_case,
                self.use_regex,
                self.hide_non_matching,
                self.search_all_columns,
            )
            self.error = error or ""
            return
        error = self.text.set_filter(
            needle, self.match_case, self.use_regex, self.hide_non_matching
        )
        self.error = error or ""
        self.top = 0
        # An empty search shows the tail again; a search holds the pane at the
        # first match.
        self.follow = not needle

    def match_count(self) -> int:
        """How many matches the search has, in the table or in the text."""
        if self.table and self.grid is not None:
            return self.grid.match_count()
        return self.text.match_count()

    def next_match(self) -> None:
        if self.table and self.grid is not None:
            self.grid.next_match()
            return
        self.text.next_match()
        self._reveal_current()

    def previous_match(self) -> None:
        if self.table and self.grid is not None:
            self.grid.previous_match()
            return
        self.text.previous_match()
        self._reveal_current()

    def select_row(self, step: int) -> None:
        """Move the bar down or up the rows shown; nothing in the text view."""
        if self.grid is not None:
            self.grid.move_row(step)

    def select_column(self, step: int) -> None:
        """Move the bar left or right; nothing in the text view."""
        if self.grid is not None:
            self.grid.move_column(step)

    def select_page(self, direction: int) -> None:
        """Move the bar a screen of rows; nothing in the text view."""
        if self.grid is not None:
            self.grid.page_row(direction)

    def select_column_edge(self, last: bool) -> None:
        """Put the bar on the first or the last column; nothing in the text view."""
        if self.grid is not None:
            self.grid.jump_column(last)

    def extend_column(self, step: int) -> None:
        """Shift+Left / Shift+Right in the table: grow or shrink the marked run."""
        if self.grid is not None:
            self.grid.extend_column(step)

    def click(self, x: int, y: int, toggle: bool) -> None:
        """A click in the table pane: put the bar there, or toggle a column."""
        if self.grid is None:
            return
        column = self.grid.column_at(x)
        if column is None:
            return
        if toggle:
            self.grid.toggle_column(column)
            return
        self.grid.select_cell(column, self.grid.row_at(y))

    def scope_names(self) -> list[str]:
        """The names of the columns the search looks at, in column order."""
        if self.grid is None:
            return []
        return [self.grid.columns[column] for column in self.grid.scope()]

    def select_row_edge(self, last: bool) -> None:
        """Put the bar on the first or the last row; nothing in the text view."""
        if self.grid is not None:
            self.grid.jump_row(last)

    def grow_column(self) -> None:
        """Make the column under the bar one wider."""
        if self.grid is not None:
            self.grid.grow_column()

    def shrink_column(self) -> None:
        """Make the column under the bar one narrower."""
        if self.grid is not None:
            self.grid.shrink_column()

    def reset_column(self) -> None:
        """Put the column under the bar back to its automatic width."""
        if self.grid is not None:
            self.grid.reset_column()

    def cycle_filter(self) -> None:
        """Put the column under the bar on its next true/false filter."""
        if self.grid is None or not self.grid.columns:
            return
        name = self.grid.columns[self.grid.column_index]
        applied, state = self.grid.cycle_filter()
        if not applied:
            self.message = "not a true/false column"
            return
        self.message = f"{name} = {state or 'both'}"

    def clear_filters(self) -> None:
        """Take every true/false filter off."""
        if self.grid is None:
            return
        self.message = (
            "filters cleared" if self.grid.clear_filters() else "no filters to clear"
        )

    def filter_summary(self) -> str:
        """'Active=true, Deleted=false' for the filters on, or ''."""
        return ", ".join(f"{name}={state}" for name, state in self.filters.items())

    def cycle_sort(self) -> None:
        """Put the column under the bar on its next sort and say what happened."""
        if self.grid is None or not self.grid.columns:
            return
        name = self.grid.columns[self.grid.column_index]
        self.sort_column, self.sort_descending = self.grid.cycle_sort()
        if self.sort_column is None:
            self.message = f"{name} unsorted"
        elif self.sort_descending:
            self.message = f"{name} sorted descending"
        else:
            self.message = f"{name} sorted ascending"

    def sort_summary(self) -> str:
        """'sorted Name asc' while a sort is on, or ''."""
        return describe_sort((self.sort_column, self.sort_descending))

    def selected_cell(self) -> tuple[str, str] | None:
        """The title and the whole value of the cell the bar is on, or None."""
        if self.grid is None or not self.grid.has_selection():
            return None
        return self.grid.selected_title(), self.grid.selected_value()

    def toggle_match_case(self) -> None:
        self.match_case = not self.match_case
        self.apply_search(self.needle)

    def toggle_regex(self) -> None:
        self.use_regex = not self.use_regex
        self.apply_search(self.needle)

    def toggle_hide(self) -> None:
        self.hide_non_matching = not self.hide_non_matching
        self.apply_search(self.needle)

    def toggle_search_scope(self) -> None:
        """F7: search every column, or only the one the bar is on."""
        self.search_all_columns = not self.search_all_columns
        self.apply_search(self.needle)

    def toggle_non_ascii(self) -> None:
        """Ctrl+N: show only the rows with a non-ASCII character in a value."""
        self.non_ascii_only = not self.non_ascii_only
        if self.grid is not None:
            self.grid.set_non_ascii_only(self.non_ascii_only)
        if not self.non_ascii_only:
            self.message = "all rows"
        elif self.grid is None or not self.grid.shown_rows():
            self.message = "no row holds a non-ASCII character"
        else:
            self.message = "non-ASCII rows only"

    def scroll(self, lines: int) -> None:
        """Scroll by a number of lines. At the bottom the pane follows again."""
        most = max(0, len(self.text.visible_rows()) - self._room())
        self.top = min(max(self.top + lines, 0), most)
        self.follow = self.top >= most

    def scroll_page(self, direction: int) -> None:
        self.scroll(direction * self._room())

    def scroll_home(self) -> None:
        """Go to the first row and stop following the tail."""
        self.follow = False
        self.top = 0

    def scroll_end(self) -> None:
        """Go to the last page and follow the tail again."""
        self.follow = True
        self.top = max(0, len(self.text.visible_rows()) - self._room())

    def position(self) -> Position:
        """Where the pane is right now, without waiting for the next draw.

        The border is drawn before the pane, so this works the position out
        from the current scroll state and the height the last draw recorded.
        """
        if self.table and self.grid is not None:
            spot = self.grid.position()
            return Position(
                spot.first_row,
                spot.last_row,
                spot.rows,
                0,
                "",
                spot.first_column,
                spot.last_column,
                spot.columns,
            )
        scrolling = self.text.visible_rows()
        total = len(scrolling)
        room = self._room()
        most = max(0, total - room)
        top = most if self.follow else min(max(self.top, 0), most)
        first = top + 1 if total else 0
        last = min(top + room, total)
        percent = round(100 * last / total) if total else 0
        if self.follow:
            where = "following"
        elif top == 0:
            where = "top"
        elif top >= most:
            where = "bottom"
        else:
            where = ""
        return Position(first, last, total, percent, where)

    def _new_output_path(self, folder: Path, suffix: str) -> Path | None:
        """A fresh soql-output file in folder, or None when the folder fails."""
        stamp = time.strftime("%Y%m%d-%H%M%S")
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.message = f"could not save: {exc}"
            return None
        path = Path(folder) / f"soql-output-{stamp}{suffix}"
        counter = 1
        while path.exists():
            path = Path(folder) / f"soql-output-{stamp}-{counter}{suffix}"
            counter += 1
        return path

    def save_to_file(self, folder: Path) -> None:
        """Write every captured line into folder and say what happened."""
        path = self._new_output_path(folder, ".txt")
        if path is None:
            return
        try:
            with path.open("w", encoding="utf-8", newline="\n") as handle:
                handle.write("\n".join(self.buffer.lines()) + "\n")
        except OSError as exc:
            self.message = f"could not save: {exc}"
            return
        self.message = f"saved {path}"

    def export_table(self) -> tuple[list[str], list[list[str]]] | None:
        """The columns and the rows the pane is showing, or None without a table.

        The search, F4 hide and the true/false filters all apply, exactly as
        they do for the CSV. The search follows the scope of the table on
        screen; with the table off there is no column for the bar to be on,
        so it looks at every column.
        """
        data = table_data("\n".join(self.buffer.lines()))
        if data is None:
            return None
        grid = TableGrid(*data)
        if self.grid is None:
            all_columns = True
        else:
            grid.column_index = min(
                self.grid.column_index, max(grid.column_count - 1, 0)
            )
            all_columns = self.search_all_columns
            grid.copy_marks(self.grid)
        grid.set_search(
            self.needle,
            self.match_case,
            self.use_regex,
            self.hide_non_matching,
            all_columns,
        )
        grid.set_filters(self.filters)
        grid.set_sort(self.sort_column, self.sort_descending)
        grid.set_non_ascii_only(self.non_ascii_only)
        return grid.columns, grid.csv_rows()

    def save_table_csv(self, folder: Path) -> None:
        """Write the table rows the pane is showing as CSV, and say what happened."""
        data = self.export_table()
        if data is None:
            self.message = "not a JSON list of records"
            return
        columns, rows = data
        path = self._new_output_path(folder, ".csv")
        if path is None:
            return
        try:
            # utf-8-sig writes the BOM Excel needs to read accented characters,
            # and newline="" leaves the line endings to the csv writer.
            with path.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(columns)
                for row in rows:
                    writer.writerow(row)
        except OSError as exc:
            self.message = f"could not save: {exc}"
            return
        self.message = f"saved {path}"

    def _reveal_current(self) -> None:
        current = self.text.current()
        if current is None:
            return
        row = self.text.visible_row(current.line_index)
        if row is None:
            return
        self.follow = False
        room = self._room()
        if row < self.top:
            self.top = row
        elif row >= self.top + room:
            self.top = row - room + 1
