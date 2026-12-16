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

from .jsontable import pad_table, table_data, table_lines
from .output import Match, OutputBuffer

# In the table the first two lines, the column names and the rule under them,
# are drawn at the top of the pane and never scroll.
FROZEN_ROWS = 2


@dataclass(frozen=True)
class Position:
    """Where the pane is: the rows on screen and how far down they sit.

    first, last and total count the rows that scroll, so in the table the
    locked header is not counted. percent is the last row over the total, the
    way vim shows it. where is "top", "bottom", "following" or "".
    """

    first: int
    last: int
    total: int
    percent: int
    where: str
    left: int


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


def _slice_fragments(
    fragments: StyleAndTextTuples, left: int, width: int
) -> StyleAndTextTuples:
    """The part of a styled row between left and left + width."""
    if left <= 0 and sum(len(text) for _style, text in fragments) <= width:
        return fragments
    out: StyleAndTextTuples = []
    position = 0
    room = width
    for style, text in fragments:
        if room <= 0:
            break
        skip = left - position
        position += len(text)
        if skip >= len(text):
            continue
        piece = text[max(skip, 0) :]
        if len(piece) > room:
            piece = piece[:room]
        out.append((style, piece))
        room -= len(piece)
    return out


class OutputView:
    """The state of the full-screen output view."""

    def __init__(self, buffer: OutputBuffer | None = None) -> None:
        self.buffer = buffer if buffer is not None else OutputBuffer()
        self.table_buffer: OutputBuffer | None = None
        self.table = False
        self.needle = ""
        self.match_case = False
        self.use_regex = False
        self.hide_non_matching = False
        self.top = 0
        self.left = 0
        self.follow = True
        self.height = 1
        self.width = 1
        self.error = ""
        self.message = ""

    @property
    def active(self) -> OutputBuffer:
        """The buffer the pane is showing: the table when it is on."""
        if self.table and self.table_buffer is not None:
            return self.table_buffer
        return self.buffer

    def append_lines(self, lines: list[str]) -> None:
        self.buffer.append_lines(lines)
        if self.table:
            self._rebuild_table()

    def toggle_table(self) -> None:
        """Switch between the captured text and a table built from it."""
        if self.table:
            self.table = False
            self.table_buffer = None
            self.left = 0
            self.apply_search(self.needle)
            return
        if not self._rebuild_table():
            self.message = "not a JSON list of records"

    def _rebuild_table(self) -> bool:
        """Rebuild the table from the captured text; False when there is none."""
        lines = table_lines("\n".join(self.buffer.lines()))
        self.left = 0
        if lines is None:
            self.table = False
            self.table_buffer = None
            self.apply_search(self.needle)
            return False
        self.table_buffer = OutputBuffer()
        self.table_buffer.append_lines(lines)
        self.table = True
        self.apply_search(self.needle)
        return True

    def scroll_side(self, columns: int) -> None:
        """Move the table sideways; the text view does not scroll sideways."""
        if not self.table:
            return
        most = max(0, self.active.widest_line() - max(1, self.width))
        self.left = min(max(self.left + columns, 0), most)

    def _scroll_rows(self) -> list[tuple[int, str]]:
        """The rows that scroll; in the table the locked header sits above them."""
        visible = self.active.visible_rows()
        if self.table:
            return [row for row in visible if row[0] >= FROZEN_ROWS]
        return visible

    def _room(self) -> int:
        """How many scrolling rows the pane holds."""
        return max(1, self.height - (FROZEN_ROWS if self.table else 0))

    def rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        """The rows to draw for a pane of this size.

        The height is only known here, so the pane's own height is recorded
        for the scrolling methods, and following the tail is applied here. In
        the table the locked header is drawn first and the data rows follow.
        """
        self.height = height
        self.width = width
        active = self.active
        scrolling = self._scroll_rows()
        room = self._room()
        most = max(0, len(scrolling) - room)
        if self.follow:
            self.top = most
        self.top = min(max(self.top, 0), most)
        if self.table:
            self.left = min(self.left, max(0, active.widest_line() - max(1, width)))
        by_line = active.matches_by_line()
        current = active.current()
        rows: list[StyleAndTextTuples] = []
        if self.table:
            for index in range(min(FROZEN_ROWS, active.line_count())):
                fragments = _line_fragments(
                    active.line(index), by_line.get(index, []), current
                )
                fragments = _slice_fragments(fragments, self.left, width)
                if index == 0:
                    fragments = [
                        (f"{style} class:table.header".strip(), text)
                        for style, text in fragments
                    ]
                rows.append(fragments)
        for row in range(self.top, min(self.top + room, len(scrolling))):
            line_index, text = scrolling[row]
            fragments = _line_fragments(text, by_line.get(line_index, []), current)
            if self.table:
                fragments = _slice_fragments(fragments, self.left, width)
            rows.append(fragments)
        return rows

    def apply_search(self, needle: str) -> None:
        """Run the search for this needle with the current flags."""
        self.needle = needle
        error = self.active.set_filter(
            needle, self.match_case, self.use_regex, self.hide_non_matching
        )
        self.error = error or ""
        self.message = ""
        self.top = 0
        # An empty search shows the tail again; a search holds the pane at the
        # first match.
        self.follow = not needle

    def toggle_match_case(self) -> None:
        self.match_case = not self.match_case
        self.apply_search(self.needle)

    def toggle_regex(self) -> None:
        self.use_regex = not self.use_regex
        self.apply_search(self.needle)

    def toggle_hide(self) -> None:
        self.hide_non_matching = not self.hide_non_matching
        self.apply_search(self.needle)

    def next_match(self) -> None:
        self.active.next_match()
        self._reveal_current()

    def previous_match(self) -> None:
        self.active.previous_match()
        self._reveal_current()

    def scroll(self, lines: int) -> None:
        """Scroll by a number of lines. At the bottom the pane follows again."""
        most = max(0, len(self._scroll_rows()) - self._room())
        self.top = min(max(self.top + lines, 0), most)
        self.follow = self.top >= most

    def scroll_page(self, direction: int) -> None:
        self.scroll(direction * self._room())

    def scroll_home(self) -> None:
        """Go to the first row and stop following the tail."""
        self.follow = False
        self.top = 0

    def position(self) -> Position:
        """Where the pane is right now, without waiting for the next draw.

        The border is drawn before the pane, so this works the position out
        from the current scroll state and the height the last draw recorded.
        """
        scrolling = self._scroll_rows()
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
        return Position(
            first, last, total, percent, where, self.left if self.table else 0
        )

    def scroll_end(self) -> None:
        """Go to the last page and follow the tail again."""
        self.follow = True
        self.top = max(0, len(self._scroll_rows()) - self._room())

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

    def _shown_table_rows(self, lines: list[str]) -> list[int]:
        """The table lines the pane is showing, with the search flags in force."""
        scratch = OutputBuffer()
        scratch.append_lines(lines)
        scratch.set_filter(
            self.needle, self.match_case, self.use_regex, self.hide_non_matching
        )
        return [
            index for index, _text in scratch.visible_rows() if index >= FROZEN_ROWS
        ]

    def save_table_csv(self, folder: Path) -> None:
        """Write the table rows the pane is showing as CSV, and say what happened."""
        data = table_data("\n".join(self.buffer.lines()))
        if data is None:
            self.message = "not a JSON list of records"
            return
        columns, rows = data
        shown = self._shown_table_rows(pad_table(columns, rows))
        path = self._new_output_path(folder, ".csv")
        if path is None:
            return
        try:
            # utf-8-sig writes the BOM Excel needs to read accented characters,
            # and newline="" leaves the line endings to the csv writer.
            with path.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(columns)
                for index in shown:
                    writer.writerow(rows[index - FROZEN_ROWS])
        except OSError as exc:
            self.message = f"could not save: {exc}"
            return
        self.message = f"saved {path}"

    def _reveal_current(self) -> None:
        active = self.active
        current = active.current()
        if current is None:
            return
        if self.table and current.line_index < FROZEN_ROWS:
            # The locked header is always on screen, so nothing has to move.
            return
        row = active.visible_row(current.line_index)
        if row is None:
            return
        if self.table:
            # The visible row counts the locked lines that are still visible;
            # the data rows start after them.
            row -= sum(
                1
                for index in range(FROZEN_ROWS)
                if active.visible_row(index) is not None
            )
        self.follow = False
        room = self._room()
        if row < self.top:
            self.top = row
        elif row >= self.top + room:
            self.top = row - room + 1
