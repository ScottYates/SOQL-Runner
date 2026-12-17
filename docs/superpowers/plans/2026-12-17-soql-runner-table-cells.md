# SOQL Runner table cells, selection and find — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** In the table view, cap every column at 30 on screen with a `>` mark, move a selection bar between cells, open the whole value of a cell in a dialog, and make F3 / Shift+F3 step through matches with Ctrl+R toggling regex.

**Architecture:** A new module `soqlrunner/tablegrid.py` owns the table: the full value of every cell, the 30 column cap, the bar, the scrolling (down, and sideways by whole columns), the search over whole cell values, and the text the dialog needs. `OutputView` keeps the text view exactly as it is and delegates to a `TableGrid` while the table is on. `tui.py` binds the keys, draws the border readout, and adds a full-screen dialog for a cell, the same pattern as the field picker.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest` run with `python -m unittest discover -s tests -t .`

## Global Constraints

- No new dependencies: prompt_toolkit 3.0.53 and the standard library only.
- Every file is written with `encoding="utf-8"` and LF line endings. There is no `.gitattributes` and no CRLF normaliser is run.
- Tests live in `tests/`, and anything they write goes under the git-ignored `tests/.tmp/`.
- A column is drawn at most 30 wide; a cell that does not fit shows its first 29 characters then `>`.
- The search in the table runs over the whole cell value, never over the capped text, and never over the header cells.
- The CSV keeps writing the full cell values.
- The table no longer follows the tail: the bar is the anchor.
- Shift+F3 is bound as the key pair Escape then F3, because prompt_toolkit has no `Shift+F3` key name and the Windows console reports Shift+F3 as a plain F3. Shift+Tab stays as the find-previous alias.
- One commit per task with a conventional commit message, pushed to `main` after that task's tests pass. Plan checkboxes are left unticked in the committed file.
- Never append `2>&1` to a `python -m unittest` command (PowerShell 5.1 has no `&&`).

## File Structure

| File | Responsibility |
| --- | --- |
| `soqlrunner/tablegrid.py` (new) | The table: full cell values, the 30 column cap, the bar, the scrolling, the search over cells, the text the dialog needs, and the rows for the CSV |
| `soqlrunner/outputview.py` (modify) | Keeps the text view; holds a `TableGrid` while the table is on and delegates to it; writes the CSV from the grid |
| `soqlrunner/console_input.py` (modify) | Reports Shift+F3 as Escape then F3 from the Windows key records |
| `soqlrunner/tui.py` (modify) | The keys for the bar, F3 / Shift+F3 / Ctrl+R, the border readout, the flags and hint lines, and the cell dialog |
| `tests/test_tablegrid.py` (new) | The grid on its own |
| `tests/test_outputview.py` (modify) | The output view delegating to the grid, the border position, and the CSV |
| `tests/test_tui.py` (modify) | The keys, the border and the dialog, driven headless |
| `tests/test_console_input.py` (modify) | The Shift+F3 key presses |
| `README.md` (modify) | The output view keys and the table |

`soqlrunner/jsontable.py` is not changed: `table_data` still builds the columns and the rows, and `pad_table` / `table_lines` stay for the tests that already cover them.

---

### Task 1: Shift+F3 as its own key

**Files:**
- Modify: `soqlrunner/console_input.py:14-32`
- Test: `tests/test_console_input.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `soqlrunner.console_input.shift_f3_presses(virtual_key_code, control_key_state) -> list[KeyPress] | None`, plus the constants `VK_F3`, `SHIFT_PRESSED`, `CTRL_PRESSED`, `ALT_PRESSED`. Task 7 binds the pair `Escape`, `F3` to find-previous.

prompt_toolkit has no key name for Shift+F3 (`KeyBindings.add("s-f3")` raises `ValueError: Invalid key: s-f3`), and the Windows key records report Shift+F3 as a plain F3. Escape followed by F3 is a pair prompt_toolkit already understands — the interface already binds `escape`, `c-j` for Ctrl+Enter — and the VT parser turns the bytes `\x1b\x1bOR` into exactly `Escape` then `F3`.

- [ ] **Step 1: Write the failing test**

In `tests/test_console_input.py`, add these imports directly after `import unittest`, and delete the now duplicated `from prompt_toolkit.keys import Keys` line inside the `if sys.platform == "win32":` block:

```python
from prompt_toolkit.keys import Keys

from soqlrunner.console_input import (
    ALT_PRESSED,
    CTRL_PRESSED,
    SHIFT_PRESSED,
    VK_F3,
    shift_f3_presses,
)
```

Add this class at the end of the file. It runs on every platform:

```python
class ShiftF3Test(unittest.TestCase):
    """Shift+F3 has to be told from F3 before the interface can bind both."""

    def test_shift_f3_is_escape_then_f3(self):
        presses = shift_f3_presses(VK_F3, SHIFT_PRESSED)

        self.assertEqual([press.key for press in presses], [Keys.Escape, Keys.F3])

    def test_f3_on_its_own_is_left_alone(self):
        self.assertIsNone(shift_f3_presses(VK_F3, 0))

    def test_another_key_with_shift_is_left_alone(self):
        self.assertIsNone(shift_f3_presses(0x41, SHIFT_PRESSED))

    def test_ctrl_shift_f3_is_left_alone(self):
        self.assertIsNone(shift_f3_presses(VK_F3, SHIFT_PRESSED | CTRL_PRESSED))

    def test_alt_shift_f3_is_left_alone(self):
        self.assertIsNone(shift_f3_presses(VK_F3, SHIFT_PRESSED | ALT_PRESSED))
```

Add this method to the existing `CtrlEnterReaderTest` class, which is skipped off Windows:

```python
    def test_shift_f3_in_the_reader_becomes_escape_then_f3(self):
        keys = self.keys_for(
            virtual_key=VK_F3,
            char="\x00",
            control_state=ConsoleInputReader.SHIFT_PRESSED,
        )

        self.assertEqual([key.key for key in keys], [Keys.Escape, Keys.F3])
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_console_input -v`

Expected: FAIL with `ImportError: cannot import name 'shift_f3_presses' from 'soqlrunner.console_input'`

- [ ] **Step 3: Write the implementation**

In `soqlrunner/console_input.py`, replace the import block and the constants so the key presses are importable on every platform:

```python
from __future__ import annotations

import sys

from prompt_toolkit.input import Input
from prompt_toolkit.key_binding.key_processor import KeyPress
from prompt_toolkit.keys import Keys

# The console reports Shift+F3 as a plain F3, and prompt_toolkit has no key
# name for it, so the pair Escape then F3 stands for it.
VK_F3 = 0x72
SHIFT_PRESSED = 0x0010
CTRL_PRESSED = 0x0008 | 0x0004
ALT_PRESSED = 0x0002 | 0x0001


def shift_f3_presses(
    virtual_key_code: int, control_key_state: int
) -> list[KeyPress] | None:
    """The key presses for Shift+F3 on its own, or None for any other key.

    Without this F3 and Shift+F3 cannot be told apart, because the console
    reports both as F3 and prompt_toolkit has no Shift+F3. Escape followed by
    F3 is a pair prompt_toolkit already understands, and the interface binds
    it to find-previous. Ctrl and Alt are left alone, so Ctrl+Shift+F3 still
    reaches whatever the terminal does with it.
    """
    if virtual_key_code != VK_F3:
        return None
    if not control_key_state & SHIFT_PRESSED:
        return None
    if control_key_state & (CTRL_PRESSED | ALT_PRESSED):
        return None
    return [KeyPress(Keys.Escape, ""), KeyPress(Keys.F3, "")]


if sys.platform == "win32":
    from ctypes import pointer, windll, wintypes

    from prompt_toolkit.input.win32 import (
        ConsoleInputReader,
        Win32Input,
        raw_mode,
    )

    VK_RETURN = 0x0D
    ENABLE_VIRTUAL_TERMINAL_INPUT = 0x0200
```

Then make the reader ask for those presses first:

```python
    class CtrlEnterReader(ConsoleInputReader):
        """The key record reader, with Ctrl+Enter reported as meta-enter."""

        def _event_to_key_presses(self, ev):
            if ev.KeyDown:
                presses = shift_f3_presses(ev.VirtualKeyCode, ev.ControlKeyState)
                if presses is not None:
                    return presses
            if (
                ev.KeyDown
                and ev.VirtualKeyCode == VK_RETURN
                and ev.ControlKeyState
                & (self.LEFT_CTRL_PRESSED | self.RIGHT_CTRL_PRESSED)
            ):
                return [KeyPress(Keys.Escape, ""), KeyPress(Keys.ControlJ, "")]
            return super()._event_to_key_presses(ev)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_console_input -v`

Expected: OK. The five `ShiftF3Test` cases run everywhere; the reader and raw-mode classes skip off Windows.

- [ ] **Step 5: Commit and push**

```powershell
git add soqlrunner/console_input.py tests/test_console_input.py
git commit -m "feat: tell Shift+F3 from F3 in the Windows key records"
git push origin main
```

---

### Task 2: the grid's cells, the 30 column cap and the wrapping

**Files:**
- Create: `soqlrunner/tablegrid.py`
- Test: `tests/test_tablegrid.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `soqlrunner.tablegrid` with the constants `MAX_WIDTH`, `CUT_MARK`, `EMPTY_CELL`, `SEPARATOR`, `RULE`; the dataclasses `CellMatch(row, column, start, end)` and `GridPosition(first_row, last_row, rows, first_column, last_column, columns)`; the functions `fit(text, width) -> str` and `wrap_text(text, width) -> list[str]`; and `TableGrid(columns, rows)` with `columns`, `row_count`, `column_count`, `cell(row, column)`, `display_width(column)`, `shown_cell(row, column)` and `shown_header(column)`. Tasks 3 to 6 build on these.

- [ ] **Step 1: Write the failing test**

Create `tests/test_tablegrid.py`:

```python
"""Tests for the table grid: the cells, the bar, the scrolling and the search."""

import unittest

from soqlrunner.tablegrid import MAX_WIDTH, TableGrid, wrap_text


def row_text(row):
    return "".join(text for _style, text in row)


class GridDataTest(unittest.TestCase):
    def grid(self):
        return TableGrid(
            ["Id", "Name"],
            [["006", "First"], ["007", "Second"]],
        )

    def test_the_whole_value_of_a_cell_is_kept(self):
        grid = TableGrid(["Name"], [["x" * 100]])

        self.assertEqual(len(grid.cell(0, 0)), 100)

    def test_a_column_is_as_wide_as_its_widest_cell(self):
        grid = self.grid()

        self.assertEqual(grid.display_width(0), 3)
        self.assertEqual(grid.display_width(1), 6)

    def test_a_column_is_capped_at_thirty(self):
        grid = TableGrid(["Name"], [["x" * 100]])

        self.assertEqual(MAX_WIDTH, 30)
        self.assertEqual(grid.display_width(0), MAX_WIDTH)

    def test_a_cell_that_does_not_fit_shows_a_mark(self):
        grid = TableGrid(["Name"], [["x" * 100]])

        shown = grid.shown_cell(0, 0)

        self.assertEqual(len(shown), 30)
        self.assertEqual(shown, "x" * 29 + ">")

    def test_a_column_name_that_does_not_fit_shows_a_mark(self):
        grid = TableGrid(["y" * 40], [[""]])

        self.assertEqual(grid.shown_header(0), "y" * 29 + ">")

    def test_a_short_cell_is_padded_to_its_column(self):
        grid = self.grid()

        self.assertEqual(grid.shown_cell(0, 0), "006")
        self.assertEqual(grid.shown_cell(0, 1), "First ")
        self.assertEqual(grid.shown_cell(1, 1), "Second")

    def test_the_counts_are_the_rows_and_the_columns(self):
        grid = self.grid()

        self.assertEqual(grid.row_count, 2)
        self.assertEqual(grid.column_count, 2)


class WrapTextTest(unittest.TestCase):
    def test_a_long_value_is_broken_on_spaces(self):
        self.assertEqual(wrap_text("alpha beta gamma", 10), ["alpha beta", "gamma"])

    def test_a_word_longer_than_the_width_is_broken(self):
        self.assertEqual(wrap_text("abcdefghij", 4), ["abcd", "efgh", "ij"])

    def test_a_line_break_in_the_value_starts_a_new_line(self):
        self.assertEqual(wrap_text("one\ntwo", 10), ["one", "two"])

    def test_an_empty_value_is_one_empty_line(self):
        self.assertEqual(wrap_text("", 10), [""])
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: FAIL with `ModuleNotFoundError: No module named 'soqlrunner.tablegrid'`

- [ ] **Step 3: Write the implementation**

Create `soqlrunner/tablegrid.py`:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: OK, 11 tests.

- [ ] **Step 5: Commit and push**

```powershell
git add soqlrunner/tablegrid.py tests/test_tablegrid.py
git commit -m "feat: add the table grid with the 30 column cap"
git push origin main
```

---

### Task 3: the bar, the scrolling and the drawing

**Files:**
- Modify: `soqlrunner/tablegrid.py`
- Test: `tests/test_tablegrid.py`

**Interfaces:**
- Consumes: `TableGrid`, `fit`, `CellMatch`, `GridPosition`, `SEPARATOR`, `RULE` from Task 2.
- Produces: the view state `top`, `left`, `height`, `width`, `row_index`, `column_index`; the methods `shown_rows()`, `has_selection()`, `move_row(step)`, `move_column(step)`, `page_row(direction)`, `jump_column(last)`, `reveal()`, `rows(height, width) -> list[StyleAndTextTuples]` and `position() -> GridPosition`. `row_index` counts the rows shown, not the data rows. Tasks 4 to 8 use these.

- [ ] **Step 1: Write the failing tests**

Add these classes to `tests/test_tablegrid.py`:

```python
class SelectionTest(unittest.TestCase):
    def grid(self, rows=5, columns=4):
        return TableGrid(
            [f"c{index}" for index in range(columns)],
            [
                [f"r{row}c{column}" for column in range(columns)]
                for row in range(rows)
            ],
        )

    def test_the_bar_starts_on_the_first_cell(self):
        grid = self.grid()

        self.assertEqual((grid.row_index, grid.column_index), (0, 0))

    def test_right_moves_to_the_next_column(self):
        grid = self.grid()

        grid.move_column(1)

        self.assertEqual(grid.column_index, 1)

    def test_right_stops_at_the_last_column(self):
        grid = self.grid()

        grid.move_column(100)

        self.assertEqual(grid.column_index, 3)

    def test_left_stops_at_the_first_column(self):
        grid = self.grid()

        grid.move_column(-1)

        self.assertEqual(grid.column_index, 0)

    def test_down_moves_to_the_next_row(self):
        grid = self.grid()

        grid.move_row(1)

        self.assertEqual(grid.row_index, 1)

    def test_down_stops_at_the_last_row(self):
        grid = self.grid()

        grid.move_row(100)

        self.assertEqual(grid.row_index, 4)

    def test_up_stops_at_the_first_row(self):
        grid = self.grid()

        grid.move_row(-1)

        self.assertEqual(grid.row_index, 0)

    def test_home_and_end_jump_to_the_first_and_last_column(self):
        grid = self.grid()

        grid.jump_column(True)
        self.assertEqual(grid.column_index, 3)

        grid.jump_column(False)
        self.assertEqual(grid.column_index, 0)

    def test_a_page_moves_a_screen_of_rows(self):
        grid = self.grid(rows=20)
        # The header and the rule take two rows, so a pane of six holds four.
        grid.rows(6, 40)

        grid.page_row(1)

        self.assertEqual(grid.row_index, 4)

    def test_a_table_with_no_rows_has_no_bar(self):
        grid = TableGrid(["Id"], [])

        self.assertFalse(grid.has_selection())
        grid.move_row(1)
        grid.move_column(1)
        self.assertEqual((grid.row_index, grid.column_index), (0, 0))


class ScrollTest(unittest.TestCase):
    def grid(self, rows=20):
        return TableGrid(
            ["Id", "Name"],
            [[f"{row:03d}", f"row {row}"] for row in range(rows)],
        )

    def test_the_pane_scrolls_down_to_keep_the_bar_visible(self):
        grid = self.grid()
        grid.rows(6, 40)

        grid.move_row(10)

        self.assertEqual(grid.top, 7)

    def test_the_pane_scrolls_back_up_at_the_top_edge(self):
        grid = self.grid()
        grid.rows(6, 40)
        grid.move_row(10)

        grid.move_row(-10)

        self.assertEqual(grid.top, 0)

    def test_the_pane_scrolls_sideways_to_keep_the_bar_visible(self):
        grid = TableGrid(
            [f"column{index}" for index in range(6)],
            [[f"value{index}" for index in range(6)]],
        )
        grid.rows(5, 30)

        grid.move_column(5)

        spot = grid.position()
        self.assertGreater(grid.left, 0)
        self.assertLessEqual(spot.first_column, 6)
        self.assertGreaterEqual(spot.last_column, 6)

    def test_the_selected_cell_is_drawn_reversed(self):
        grid = self.grid()

        row = grid.rows(6, 40)[2]

        selected = [text for style, text in row if "class:cell.selected" in style]
        self.assertEqual("".join(selected), "000")

    def test_the_header_of_the_selected_column_is_marked(self):
        grid = self.grid()
        grid.move_column(1)

        header = grid.rows(6, 40)[0]

        marked = [text for style, text in header if "class:cell.selected" in style]
        self.assertEqual("".join(marked), "Name")

    def test_the_header_and_the_rule_are_the_first_two_rows(self):
        grid = self.grid()

        rows = grid.rows(6, 40)

        self.assertEqual(row_text(rows[0]).rstrip(), "Id  | Name")
        self.assertTrue(set(row_text(rows[1])) <= set("-+"))
        self.assertEqual(len(row_text(rows[1])), len(row_text(rows[0])))
        self.assertTrue(row_text(rows[2]).startswith("000"))

    def test_a_table_with_no_rows_draws_only_the_header(self):
        grid = TableGrid(["Id"], [])

        rows = grid.rows(6, 40)

        self.assertEqual(len(rows), 2)


class GridPositionTest(unittest.TestCase):
    def test_the_position_names_the_rows_and_the_columns_on_screen(self):
        grid = TableGrid(
            ["Id", "Name"],
            [[f"{row:03d}", f"row {row}"] for row in range(40)],
        )
        # A pane of twelve rows holds ten data rows.
        grid.rows(12, 40)

        grid.move_row(20)

        spot = grid.position()
        self.assertEqual((spot.first_row, spot.last_row, spot.rows), (12, 21, 40))
        self.assertEqual(
            (spot.first_column, spot.last_column, spot.columns), (1, 2, 2)
        )

    def test_an_empty_table_has_nothing_on_screen(self):
        grid = TableGrid([], [])

        grid.rows(6, 40)

        spot = grid.position()
        self.assertEqual((spot.first_row, spot.last_row, spot.rows), (0, 0, 0))
        self.assertEqual(
            (spot.first_column, spot.last_column, spot.columns), (0, 0, 0)
        )
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: FAIL with `AttributeError: 'TableGrid' object has no attribute 'row_index'`

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tablegrid.py`, add the import for the styled rows under the existing `from dataclasses import dataclass`:

```python
from prompt_toolkit.formatted_text import StyleAndTextTuples
```

Add this function after `wrap_text`:

```python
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
```

Replace `TableGrid.__init__` with this, which adds the view state:

```python
    def __init__(self, columns: list[str], rows: list[list[str]]) -> None:
        self.columns = list(columns)
        self._rows = [list(row) for row in rows]
        self._widths: list[int] | None = None
        self.needle = ""
        self.match_case = False
        self.use_regex = False
        self.hide_non_matching = False
        self.error = ""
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
```

Add these methods to `TableGrid`, after `shown_header`:

```python
    def shown_rows(self) -> list[int]:
        """The data rows the pane shows, in order.

        The list is built once per change and handed out again, so treat it as
        read-only.
        """
        if self._shown is None:
            self._shown = list(range(self.row_count))
        return self._shown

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
        self.column_index = min(
            max(self.column_index + step, 0), self.column_count - 1
        )
        self.reveal()

    def page_row(self, direction: int) -> None:
        """Move the bar a screen of rows down or up."""
        self.move_row(direction * self._room())

    def jump_column(self, last: bool) -> None:
        """Put the bar on the first or the last column of the current row."""
        if not self.columns:
            return
        self.column_index = self.column_count - 1 if last else 0
        self.reveal()

    def rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        """The rows to draw for a pane of this size: header, rule, then data.

        The size is only known here, so it is kept for the keys that move by a
        page and for the scrolling.
        """
        self.height = max(1, height)
        self.width = max(1, width)
        self._clamp()
        first, last = self._column_span()
        header: StyleAndTextTuples = []
        rule: StyleAndTextTuples = []
        for column in range(first, last + 1):
            if header:
                header.append(("", SEPARATOR))
                rule.append(("", RULE))
            style = "class:table.header"
            if column == self.column_index:
                style += " class:cell.selected"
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: OK, 30 tests (11 from Task 2 and 19 new).

- [ ] **Step 5: Commit and push**

```powershell
git add soqlrunner/tablegrid.py tests/test_tablegrid.py
git commit -m "feat: move a selection bar across the table cells"
git push origin main
```

---

### Task 4: the search over whole cell values

**Files:**
- Modify: `soqlrunner/tablegrid.py`
- Test: `tests/test_tablegrid.py`

**Interfaces:**
- Consumes: `compile_needle(needle, match_case, use_regex)` from `soqlrunner/output.py`, and the view state from Task 3.
- Produces: `set_search(needle, match_case, use_regex, hide_non_matching) -> str | None`, `next_match()`, `previous_match()`, `match_count() -> int`, `inherit(other: TableGrid)`, `csv_rows() -> list[list[str]]`, `selected_title() -> str` and `selected_value() -> str`. Tasks 5 to 8 use these.

- [ ] **Step 1: Write the failing tests**

Add these classes to `tests/test_tablegrid.py`:

```python
class SearchTest(unittest.TestCase):
    def grid(self):
        return TableGrid(
            ["Id", "Name"],
            [["006", "alpha"], ["007", "beta"], ["008", "alpha"]],
        )

    def test_a_match_hidden_past_the_cap_is_still_found(self):
        grid = TableGrid(["Name"], [["x" * 29 + "needle"]])

        grid.set_search("needle", False, False, False)

        self.assertEqual(grid.match_count(), 1)
        self.assertEqual((grid.row_index, grid.column_index), (0, 0))

    def test_header_cells_are_not_searched(self):
        grid = self.grid()

        grid.set_search("Name", False, False, False)

        self.assertEqual(grid.match_count(), 0)

    def test_a_new_search_puts_the_bar_on_the_first_match(self):
        grid = self.grid()

        grid.set_search("beta", False, False, False)

        self.assertEqual((grid.row_index, grid.column_index), (1, 1))

    def test_a_search_that_matches_nothing_puts_the_bar_on_the_first_row(self):
        grid = self.grid()

        grid.set_search("nothing here", False, False, False)

        self.assertEqual((grid.row_index, grid.column_index), (0, 0))

    def test_next_match_moves_to_the_next_cell_and_wraps(self):
        grid = self.grid()
        grid.set_search("alpha", False, False, False)

        grid.next_match()
        self.assertEqual((grid.row_index, grid.column_index), (2, 1))

        grid.next_match()
        self.assertEqual((grid.row_index, grid.column_index), (0, 1))

    def test_previous_match_moves_back_and_wraps(self):
        grid = self.grid()
        grid.set_search("alpha", False, False, False)

        grid.previous_match()

        self.assertEqual((grid.row_index, grid.column_index), (2, 1))

    def test_stepping_with_no_search_does_nothing(self):
        grid = self.grid()

        grid.next_match()
        grid.previous_match()

        self.assertEqual((grid.row_index, grid.column_index), (0, 0))

    def test_the_current_match_is_reversed(self):
        grid = self.grid()
        grid.set_search("alpha", False, False, False)

        row = grid.rows(5, 40)[2]

        marked = [text for style, text in row if "class:reverse" in style]
        self.assertEqual("".join(marked), "alpha")

    def test_hide_leaves_only_the_rows_with_a_match(self):
        grid = self.grid()

        grid.set_search("alpha", False, False, True)

        self.assertEqual(grid.shown_rows(), [0, 2])

    def test_an_invalid_pattern_changes_nothing(self):
        grid = self.grid()
        grid.set_search("alpha", False, False, False)

        error = grid.set_search("[", False, True, False)

        self.assertTrue(error)
        self.assertEqual(grid.needle, "alpha")
        self.assertEqual(grid.match_count(), 2)

    def test_match_case_is_honoured(self):
        grid = self.grid()

        grid.set_search("ALPHA", True, False, False)

        self.assertEqual(grid.match_count(), 0)


class InheritTest(unittest.TestCase):
    def test_a_rebuilt_grid_keeps_the_search_and_the_bar(self):
        first = TableGrid(["Id", "Name"], [["006", "alpha"], ["007", "beta"]])
        first.set_search("alpha", False, False, False)
        first.rows(5, 40)

        second = TableGrid(
            ["Id", "Name"], [["006", "alpha"], ["007", "beta"], ["008", "alpha"]]
        )
        second.inherit(first)

        self.assertEqual(second.match_count(), 2)
        self.assertEqual((second.row_index, second.column_index), (0, 1))

    def test_the_bar_is_clamped_when_rows_disappear(self):
        first = TableGrid(["Id"], [["0"], ["1"], ["2"]])
        first.move_row(2)

        second = TableGrid(["Id"], [["0"]])
        second.inherit(first)

        self.assertEqual(second.row_index, 0)


class CsvRowsTest(unittest.TestCase):
    def test_the_csv_rows_hold_the_full_values(self):
        grid = TableGrid(["Name"], [["x" * 100]])

        self.assertEqual(grid.csv_rows(), [["x" * 100]])

    def test_only_the_rows_shown_are_written(self):
        grid = TableGrid(["Name"], [["alpha"], ["beta"]])
        grid.set_search("alpha", False, False, True)

        self.assertEqual(grid.csv_rows(), [["alpha"]])


class DialogTextTest(unittest.TestCase):
    def test_the_title_names_the_column_the_row_and_the_length(self):
        grid = TableGrid(["Id", "Name"], [["006", "alpha"], ["007", "beta"]])
        grid.move_column(1)
        grid.move_row(1)

        self.assertEqual(grid.selected_title(), "Name    row 2 of 2    4 characters")

    def test_the_title_counts_the_rows_of_the_table_not_the_shown_rows(self):
        grid = TableGrid(["Name"], [["alpha"], ["beta"], ["alpha"]])
        grid.set_search("alpha", False, False, True)

        self.assertEqual(grid.shown_rows(), [0, 2])
        self.assertIn("row 1 of 3", grid.selected_title())

    def test_an_empty_cell_reads_as_empty(self):
        grid = TableGrid(["Name"], [[""]])

        self.assertEqual(grid.selected_value(), "(empty)")

    def test_the_value_is_the_whole_cell(self):
        grid = TableGrid(["Name"], [["x" * 100]])

        self.assertEqual(len(grid.selected_value()), 100)

    def test_a_table_with_no_rows_has_no_title(self):
        grid = TableGrid(["Name"], [])

        self.assertEqual(grid.selected_title(), "")
        self.assertEqual(grid.selected_value(), "(empty)")
        self.assertFalse(grid.has_selection())
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: FAIL with `AttributeError: 'TableGrid' object has no attribute 'set_search'`

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tablegrid.py`, add these imports under `from __future__ import annotations`:

```python
import re

from .output import compile_needle
```

Replace `shown_rows` with this, so the search can hide rows:

```python
    def shown_rows(self) -> list[int]:
        """The data rows the pane shows: all of them, or the ones that match.

        The list is built once per change and handed out again, so treat it as
        read-only.
        """
        if self._shown is None:
            if self.needle and self.hide_non_matching:
                matched = {match.row for match in self._matches}
                self._shown = [
                    index for index in range(self.row_count) if index in matched
                ]
            else:
                self._shown = list(range(self.row_count))
        return self._shown
```

Add these methods to `TableGrid`:

```python
    def set_search(
        self,
        needle: str,
        match_case: bool,
        use_regex: bool,
        hide_non_matching: bool,
    ) -> str | None:
        """Apply a search over the whole value of every cell.

        Returns the pattern's error text and changes nothing when the pattern
        cannot be used, and None when the search was applied. A new search
        puts the bar on the first match, or on the first row shown when
        nothing matches.
        """
        try:
            pattern = compile_needle(needle, match_case, use_regex)
        except re.error as exc:
            return str(exc)
        self.needle = needle
        self.match_case = match_case
        self.use_regex = use_regex
        self.hide_non_matching = hide_non_matching
        self._shown = None
        self._matches = []
        self._by_cell = {}
        if pattern is not None:
            for row in range(self.row_count):
                for column in range(self.column_count):
                    for found in pattern.finditer(self._rows[row][column]):
                        match = CellMatch(row, column, found.start(), found.end())
                        self._matches.append(match)
                        self._by_cell.setdefault((row, column), []).append(match)
        self._current = 0 if self._matches else -1
        self.row_index = 0
        self.column_index = 0
        self.top = 0
        self.left = 0
        if self._matches:
            self._land_on(self._matches[0])
        return None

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
        """Take over the search and the bar of a grid built from earlier output.

        The rows and the columns can differ, so the bar is clamped to what
        this grid holds.
        """
        self.set_search(
            other.needle, other.match_case, other.use_regex, other.hide_non_matching
        )
        shown = self.shown_rows()
        self.row_index = min(other.row_index, max(len(shown) - 1, 0))
        self.column_index = min(other.column_index, max(self.column_count - 1, 0))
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: OK, 50 tests.

- [ ] **Step 5: Commit and push**

```powershell
git add soqlrunner/tablegrid.py tests/test_tablegrid.py
git commit -m "feat: search the whole value of every table cell"
git push origin main
```

---

### Task 5: the output view holds the grid

**Files:**
- Modify: `soqlrunner/outputview.py`
- Test: `tests/test_outputview.py`

**Interfaces:**
- Consumes: `TableGrid` from Tasks 2 to 4, and `table_data` from `soqlrunner/jsontable.py`.
- Produces: `OutputView.grid` (`TableGrid | None`), `match_count()`, `select_row(step)`, `select_column(step)`, `select_page(direction)`, `select_column_edge(last)`, `selected_cell() -> tuple[str, str] | None`, and a `Position` that carries `first_column`, `last_column` and `columns`. Tasks 6 to 8 use these.

The table no longer has a buffer of padded lines, so `table_buffer`, `scroll_side`, `_scroll_rows` and `_slice_fragments` go, and with them the sideways character offset `left`. `save_table_csv` and `_shown_table_rows` are left alone in this task and rewritten in Task 6, so the `pad_table` import and the `FROZEN_ROWS` constant stay until then.

- [ ] **Step 1: Write the failing tests**

In `tests/test_outputview.py`, replace the whole `TableViewTest` class with this:

```python
class TableViewTest(unittest.TestCase):
    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)

    def filled_json(self):
        view = OutputView()
        view.append_lines([JSON_RECORDS])
        return view

    def test_the_table_shows_the_columns_and_the_rows(self):
        view = self.filled_json()

        view.toggle_table()

        self.assertTrue(view.table)
        self.assertIsNotNone(view.grid)
        rows = view.rows(6, 40)
        self.assertIn("Id", row_text(rows[0]))
        self.assertIn("006", row_text(rows[2]))
        self.assertIn("Second", row_text(rows[3]))

    def test_the_table_says_when_the_output_is_not_json(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        view.toggle_table()

        self.assertFalse(view.table)
        self.assertIsNone(view.grid)
        self.assertEqual(view.message, "not a JSON list of records")

    def test_toggling_twice_goes_back_to_the_text(self):
        view = self.filled_json()

        view.toggle_table()
        view.toggle_table()

        self.assertFalse(view.table)
        self.assertIsNone(view.grid)
        self.assertIs(view.active, view.buffer)

    def test_searching_looks_at_the_whole_cell_values(self):
        view = self.filled_json()
        view.toggle_table()

        view.apply_search("Second")

        self.assertEqual(view.match_count(), 1)
        self.assertEqual(view.error, "")

    def test_saving_still_writes_the_raw_output(self):
        view = self.filled_json()
        view.toggle_table()

        view.save_to_file(self.tmp)

        saved = list(self.tmp.glob("soql-output-*.txt"))
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_text(encoding="utf-8"), JSON_RECORDS + "\n")


class TableSelectionTest(unittest.TestCase):
    """The bar is moved through the view, and the grid is rebuilt as output arrives."""

    def view(self):
        view = OutputView()
        view.append_lines([MANY_RECORDS])
        view.toggle_table()
        view.rows(6, 40)
        return view

    def test_the_bar_moves_through_the_view(self):
        view = self.view()

        view.select_row(1)
        view.select_column(1)

        self.assertEqual((view.grid.row_index, view.grid.column_index), (1, 1))

    def test_selecting_does_nothing_in_the_text_view(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        view.select_row(1)
        view.select_column(1)
        view.select_page(1)
        view.select_column_edge(True)

        self.assertIsNone(view.grid)

    def test_more_output_keeps_the_bar(self):
        view = OutputView()
        view.append_lines(['[{"Id": "1"}, {"Id": "2"}]'])
        view.toggle_table()
        view.select_row(1)

        view.append_lines(['[{"Id": "1"}, {"Id": "2"}, {"Id": "3"}]'])

        self.assertTrue(view.table)
        self.assertEqual(view.grid.row_index, 1)

    def test_output_that_stops_being_json_turns_the_table_off(self):
        view = OutputView()
        view.append_lines(['[{"Id": "1"}]'])
        view.toggle_table()

        view.append_lines(["not json"])

        self.assertFalse(view.table)
        self.assertIsNone(view.grid)

    def test_there_is_no_cell_to_open_in_the_text_view(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        self.assertIsNone(view.selected_cell())
```

Delete the whole `TableSideScrollTest` class: `scroll_side` and the sideways character offset are gone, and Task 3 already covers the bar scrolling sideways.

Replace the whole `TableHeaderTest` class with this:

```python
class TableHeaderTest(unittest.TestCase):
    """The column names and the rule stay at the top while the rows scroll."""

    HEIGHT = 6
    WIDTH = 40

    def table_view(self):
        view = OutputView()
        view.append_lines([MANY_RECORDS])
        view.toggle_table()
        view.rows(self.HEIGHT, self.WIDTH)
        return view

    def texts(self, view):
        return [row_text(row) for row in view.rows(self.HEIGHT, self.WIDTH)]

    def test_the_header_and_rule_are_the_first_two_rows(self):
        view = self.table_view()

        rows = self.texts(view)

        self.assertIn("Id", rows[0])
        self.assertIn("Name", rows[0])
        self.assertTrue(set(rows[1]) <= set("-+"))
        self.assertIn("000", rows[2])

    def test_the_header_stays_while_the_bar_moves_down(self):
        view = self.table_view()

        view.select_row(15)

        rows = self.texts(view)
        self.assertIn("Id", rows[0])
        self.assertIn("015", rows[-1])

    def test_the_header_row_is_bold_and_the_rows_are_not(self):
        view = self.table_view()

        rows = view.rows(self.HEIGHT, self.WIDTH)

        self.assertTrue(all("class:table.header" in style for style, _text in rows[0]))
        self.assertTrue(
            all("class:table.header" not in style for style, _text in rows[1])
        )
        self.assertTrue(
            all("class:table.header" not in style for style, _text in rows[2])
        )

    def test_a_page_moves_the_bar_a_screen_of_rows(self):
        view = self.table_view()

        view.select_page(1)

        self.assertEqual(view.grid.row_index, 4)

    def test_hide_leaves_only_the_rows_with_a_match(self):
        view = self.table_view()
        view.toggle_hide()

        view.apply_search("row 1")

        rows = self.texts(view)
        self.assertIn("Id", rows[0])
        self.assertIn("row 1", rows[2])
```

In `PositionTest`, make these three changes:

```python
    def test_the_tail_reads_as_following(self):
        view = self.filled()

        spot = view.position()

        self.assertEqual((spot.first, spot.last, spot.total), (91, 100, 100))
        self.assertEqual(spot.percent, 100)
        self.assertEqual(spot.where, "following")
        self.assertEqual(spot.columns, 0)
```

```python
    def test_the_table_counts_data_rows_only(self):
        view = OutputView()
        view.append_lines([MANY_RECORDS])
        view.toggle_table()
        view.rows(6, 40)

        spot = view.position()

        self.assertEqual((spot.first, spot.last, spot.total), (1, 4, 20))
        self.assertEqual(
            (spot.first_column, spot.last_column, spot.columns), (1, 2, 2)
        )
```

Replace `test_the_table_reports_the_sideways_offset` and `test_the_text_view_reports_no_sideways_offset` with this one test:

```python
    def test_the_text_view_reports_no_columns(self):
        view = OutputView()
        view.append_lines([WIDE_JSON])
        view.rows(5, 20)

        spot = view.position()

        self.assertEqual(
            (spot.first_column, spot.last_column, spot.columns), (0, 0, 0)
        )
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_outputview -v`

Expected: FAIL with `AttributeError: 'OutputView' object has no attribute 'grid'`

- [ ] **Step 3: Write the implementation**

In `soqlrunner/outputview.py`, replace the imports and the `Position` dataclass with this, and delete `_slice_fragments`, which only the table drawing used:

```python
from __future__ import annotations

import csv
import time
from dataclasses import dataclass
from pathlib import Path

from prompt_toolkit.formatted_text import StyleAndTextTuples

from .jsontable import pad_table, table_data
from .output import Match, OutputBuffer
from .tablegrid import TableGrid

# In the table the first two lines, the column names and the rule under them,
# are drawn at the top of the pane and never scroll. The grid draws them; this
# is left for the CSV until Task 6 rewrites it.
FROZEN_ROWS = 2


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
```

Replace `__init__`, `active`, `append_lines`, `toggle_table`, `_rebuild_table`, `scroll_side`, `_scroll_rows` and `_room` with this:

```python
    def __init__(self, buffer: OutputBuffer | None = None) -> None:
        self.buffer = buffer if buffer is not None else OutputBuffer()
        self.grid: TableGrid | None = None
        self.table = False
        self.needle = ""
        self.match_case = False
        self.use_regex = False
        self.hide_non_matching = False
        self.top = 0
        self.follow = True
        self.height = 1
        self.width = 1
        self.error = ""
        self.message = ""

    @property
    def active(self) -> OutputBuffer:
        """The captured text; while the table is on the grid draws instead."""
        return self.buffer

    def append_lines(self, lines: list[str]) -> None:
        self.buffer.append_lines(lines)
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
        if self.grid is not None:
            # More output arrived while the table was on, so the bar and the
            # search carry over to the new grid.
            grid.inherit(self.grid)
        else:
            grid.set_search(
                self.needle, self.match_case, self.use_regex, self.hide_non_matching
            )
        self.grid = grid
        self.table = True
        return True

    def _room(self) -> int:
        """How many rows the pane holds."""
        return max(1, self.height)
```

Replace `rows`, `apply_search`, `next_match` and `previous_match` with this, and add the selection methods after them:

```python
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
        scrolling = self.buffer.visible_rows()
        room = self._room()
        most = max(0, len(scrolling) - room)
        if self.follow:
            self.top = most
        self.top = min(max(self.top, 0), most)
        by_line = self.buffer.matches_by_line()
        current = self.buffer.current()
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
                needle, self.match_case, self.use_regex, self.hide_non_matching
            )
            self.error = error or ""
            return
        error = self.buffer.set_filter(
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
        return self.buffer.match_count()

    def next_match(self) -> None:
        if self.table and self.grid is not None:
            self.grid.next_match()
            return
        self.buffer.next_match()
        self._reveal_current()

    def previous_match(self) -> None:
        if self.table and self.grid is not None:
            self.grid.previous_match()
            return
        self.buffer.previous_match()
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

    def selected_cell(self) -> tuple[str, str] | None:
        """The title and the whole value of the cell the bar is on, or None."""
        if self.grid is None or not self.grid.has_selection():
            return None
        return self.grid.selected_title(), self.grid.selected_value()
```

Replace `scroll`, `scroll_page`, `scroll_home`, `scroll_end`, `position` and `_reveal_current` with this:

```python
    def scroll(self, lines: int) -> None:
        """Scroll by a number of lines. At the bottom the pane follows again."""
        most = max(0, len(self.buffer.visible_rows()) - self._room())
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
        self.top = max(0, len(self.buffer.visible_rows()) - self._room())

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
        scrolling = self.buffer.visible_rows()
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

    def _reveal_current(self) -> None:
        current = self.buffer.current()
        if current is None:
            return
        row = self.buffer.visible_row(current.line_index)
        if row is None:
            return
        self.follow = False
        room = self._room()
        if row < self.top:
            self.top = row
        elif row >= self.top + room:
            self.top = row - room + 1
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_outputview tests.test_tablegrid -v`

Expected: OK.

- [ ] **Step 5: Commit and push**

```powershell
git add soqlrunner/outputview.py tests/test_outputview.py
git commit -m "feat: draw the table from the grid in the output view"
git push origin main
```

---

### Task 6: the CSV comes from the grid

**Files:**
- Modify: `soqlrunner/outputview.py`
- Test: `tests/test_outputview.py`

**Interfaces:**
- Consumes: `TableGrid`, `table_data`.
- Produces: nothing new; `save_table_csv(folder)` keeps its signature and writes the full cell values of the rows shown.

- [ ] **Step 1: Write the failing test**

Add this method to `TableCsvTest` in `tests/test_outputview.py`:

```python
    def test_a_capped_cell_is_written_in_full(self):
        view = OutputView()
        view.append_lines(['[{"Name": "%s"}]' % ("x" * 100)])
        view.toggle_table()

        view.save_table_csv(self.tmp)

        self.assertEqual(
            self.rows_of(self.saved(self.tmp)), [["Name"], ["x" * 100]]
        )
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_outputview.TableCsvTest -v`

Expected: FAIL. The old code walks the padded lines, so it writes the capped cell, `"x" * 29 + ">"`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/outputview.py`, change the jsontable import to `from .jsontable import table_data`, delete the `FROZEN_ROWS` constant and the comment above it, and replace `_shown_table_rows` and `save_table_csv` with this:

```python
    def save_table_csv(self, folder: Path) -> None:
        """Write the table rows the pane is showing as CSV, and say what happened."""
        data = table_data("\n".join(self.buffer.lines()))
        if data is None:
            self.message = "not a JSON list of records"
            return
        grid = TableGrid(*data)
        grid.set_search(
            self.needle, self.match_case, self.use_regex, self.hide_non_matching
        )
        path = self._new_output_path(folder, ".csv")
        if path is None:
            return
        try:
            # utf-8-sig writes the BOM Excel needs to read accented characters,
            # and newline="" leaves the line endings to the csv writer.
            with path.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(grid.columns)
                for row in grid.csv_rows():
                    writer.writerow(row)
        except OSError as exc:
            self.message = f"could not save: {exc}"
            return
        self.message = f"saved {path}"
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_outputview -v`

Expected: OK.

- [ ] **Step 5: Commit and push**

```powershell
git add soqlrunner/outputview.py tests/test_outputview.py
git commit -m "feat: write the CSV from the whole cell values"
git push origin main
```

---

### Task 7: the keys, the border readout and the hints

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `OutputView.select_row`, `select_column`, `select_page`, `select_column_edge` and `match_count` from Task 5; the `Escape`, `F3` pair from Task 1.
- Produces: the table bindings, the table branch of `_output_position`, and the `cell.selected` style. Task 8 adds the dialog.

While the save offer is open the catch-all still wins for a lone key, so Shift+F3 during the offer closes the offer like any other key.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, add this constant after `F7 = "\x1b[18~"`:

```python
# Shift+F3 arrives as Escape then F3; see soqlrunner/console_input.py.
SHIFT_F3 = "\x1b" + F3
```

In `OutputViewKeysTest`, replace `test_f6_turns_json_output_into_a_table`, `test_the_arrows_scroll_the_table_sideways`, `test_the_arrows_do_not_scroll_the_text_view` and `test_home_works_in_the_table_too` with these:

```python
    async def test_f6_turns_json_output_into_a_table(self):
        tui = await self.run_and_then(
            [F6],
            runner_factory=self.factory(
                lambda: FakeRunner(lines=['[{"Id": "1", "Name": "a"}]'])
            ),
        )

        self.assertTrue(tui.output_view.table)
        self.assertIn("Name", row_text(tui.output_view.rows(6, 40)[0]))

    async def test_the_arrows_move_the_bar_in_the_table(self):
        records = '[{"Id": "1", "Name": "a"}, {"Id": "2", "Name": "b"}]'

        tui = await self.run_and_then(
            [F6, RIGHT, DOWN],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )

        grid = tui.output_view.grid
        self.assertEqual((grid.row_index, grid.column_index), (1, 1))

    async def test_the_arrows_still_scroll_the_text_view(self):
        tui = await self.run_and_then([UP], runner_factory=self.many_lines())

        self.assertFalse(tui.output_view.table)
        self.assertFalse(tui.output_view.follow)

    async def test_home_and_end_move_the_bar_across_the_columns(self):
        records = '[{"A": "1", "B": "2", "C": "3"}]'

        tui = await self.run_and_then(
            [F6, END],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )
        self.assertEqual(tui.output_view.grid.column_index, 2)

        tui = await self.run_and_then(
            [F6, END, HOME],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )
        self.assertEqual(tui.output_view.grid.column_index, 0)

    async def test_f3_moves_to_the_next_match(self):
        tui = await self.run_and_then(["o", F3, F3])

        self.assertEqual(tui.output_view.buffer.current().line_index, 1)

    async def test_shift_f3_moves_to_the_previous_match(self):
        tui = await self.run_and_then(["o", F3, F3, SHIFT_F3])

        self.assertEqual(tui.output_view.buffer.current().line_index, 0)

    async def test_ctrl_r_toggles_regex(self):
        tui = await self.run_and_then(["o|n", CTRL_R])

        self.assertTrue(tui.output_view.use_regex)
        self.assertGreater(tui.output_view.buffer.match_count(), 0)

    async def test_f3_no_longer_toggles_regex(self):
        tui = await self.run_and_then([F3])

        self.assertFalse(tui.output_view.use_regex)

    async def test_f3_steps_through_the_table_cells(self):
        records = '[{"Name": "alpha"}, {"Name": "alpha"}]'

        tui = await self.run_and_then(
            ["alpha", F6, F3],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )

        self.assertEqual(tui.output_view.grid.row_index, 1)

    async def test_page_down_moves_the_bar_a_screen_of_rows(self):
        records = "[" + ", ".join('{"Id": "%03d"}' % index for index in range(40)) + "]"

        # PAGE_DOWN is defined further down this file, next to the field picker.
        tui = await self.run_and_then(
            [F6, PAGE_DOWN],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )

        self.assertGreater(tui.output_view.grid.row_index, 0)

    async def test_shift_f3_steps_back_through_the_table_cells(self):
        records = '[{"Name": "alpha"}, {"Name": "alpha"}]'

        tui = await self.run_and_then(
            ["alpha", F6, F3, SHIFT_F3],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )

        self.assertEqual(tui.output_view.grid.row_index, 0)

    async def test_ctrl_r_toggles_regex_in_the_table(self):
        records = '[{"Name": "alpha"}]'

        tui = await self.run_and_then(
            ["al.ha", F6, CTRL_R],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )

        self.assertTrue(tui.output_view.use_regex)
        self.assertEqual(tui.output_view.match_count(), 1)
```

In `OutputBorderTest`, replace `test_the_border_says_rows_in_the_table`, `test_the_border_shows_the_sideways_offset`, `test_a_tight_label_drops_the_word_before_the_offset` and `test_a_very_tight_label_keeps_only_the_range` with these:

```python
    async def test_the_border_says_rows_in_the_table(self):
        records = "[" + ", ".join('{"Id": "%03d"}' % index for index in range(30)) + "]"

        tui = await self.run_lines([F6], lines=[records])

        top = row_text(tui.output_box.top_line(120))
        self.assertIn("rows ", top)
        self.assertIn("of 30", top)
        self.assertIn("cols 1 of 1", top)

    async def test_a_tight_label_drops_the_columns_before_the_rows(self):
        records = "[" + ", ".join('{"Id": "%03d"}' % index for index in range(30)) + "]"

        tui = await self.run_lines([F6], lines=[records])

        tight = tui._output_position(12)

        self.assertTrue(tight.startswith("rows "))
        self.assertNotIn("cols", tight)

    async def test_a_very_tight_label_keeps_only_the_range(self):
        wide = '[{"Id": "0063k00000vxnbmBAD", "Name": "%s"}]' % ("x" * 100)

        tui = await self.run_lines([F6], lines=[wide])

        self.assertTrue(tui._output_position(12).startswith("rows "))
        self.assertTrue(tui._output_position(6).endswith("..."))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.OutputViewKeysTest tests.test_tui.OutputBorderTest -v`

Expected: FAIL. `test_f3_no_longer_toggles_regex` fails because F3 still toggles regex, and `test_the_arrows_move_the_bar_in_the_table` fails because the arrows still scroll sideways.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, delete the `SIDE_STEP = 8` constant and its comment, and add this entry to `STYLE`:

```python
        "cell.selected": "reverse",
```

Replace `_output_position` with this:

```python
    def _output_position(self, room: int) -> str:
        """Where the pane is, for the right of the output box's top line.

        room is the columns the label may use. The parts that matter least are
        dropped when they do not fit, so a short border never shows half a
        word: in the table the columns on screen go first, and the range of
        rows is always kept.
        """
        view = self._output_view
        spot = view.position()
        if view.table:
            if spot.total == 0:
                return _clip("0 rows", max(0, room))
            if spot.first == spot.last:
                span = f"rows {spot.first} of {spot.total}"
            else:
                span = f"rows {spot.first}-{spot.last} of {spot.total}"
            if spot.columns:
                if spot.first_column == spot.last_column:
                    columns = f"cols {spot.first_column} of {spot.columns}"
                else:
                    columns = (
                        f"cols {spot.first_column}-{spot.last_column} "
                        f"of {spot.columns}"
                    )
                if get_cwidth(f"{span}   {columns}") <= room:
                    return f"{span}   {columns}"
            return _clip(span, max(0, room))
        noun = "lines"
        if spot.total == 0:
            return _clip(f"0 {noun}", max(0, room))
        if spot.first == spot.last:
            span = f"{noun} {spot.first} of {spot.total}"
        else:
            span = f"{noun} {spot.first}-{spot.last} of {spot.total}"
        extra = [f"{spot.percent}%"]
        if spot.where:
            extra.append(spot.where)
        while extra:
            text = "  ".join([span, *extra])
            if get_cwidth(text) <= room:
                return text
            extra.pop()
        return _clip(span, max(0, room))
```

Replace `_search_line_text` and `_output_hint_text` with this:

```python
    def _search_line_text(self) -> StyleAndTextTuples:
        view = self._output_view
        flags = [
            f"[{'x' if view.match_case else ' '}] case",
            f"[{'x' if view.use_regex else ' '}] regex",
            f"[{'x' if view.hide_non_matching else ' '}] hide",
            f"[{'x' if view.table else ' '}] table",
        ]
        parts = "   ".join(flags) + f"   {view.match_count()} matches"
        if view.table:
            parts += "   arrows move the bar"
        note = view.error or view.message
        if note:
            parts += f"   {note}"
        return [("", " " + parts)]

    def _output_hint_text(self) -> StyleAndTextTuples:
        if self._save_offer:
            return [
                (
                    "class:hint",
                    " Save: R raw output (.txt)   T table (.csv)   Esc cancel",
                )
            ]
        if self._output_view.table:
            return [
                (
                    "class:hint",
                    " Enter cell   F3 next   Shift+F3 previous   F2 case   "
                    "Ctrl+R regex   F4 hide   F6 table   Ctrl+S save   "
                    "Ctrl+X stop   Esc back",
                )
            ]
        return [
            (
                "class:hint",
                " Enter next   F3 next   Shift+F3 previous   F2 case   "
                "Ctrl+R regex   F4 hide   F6 table   Ctrl+S save   "
                "Ctrl+X stop   Esc back",
            )
        ]
```

In `_build_key_bindings`, replace everything from `@bindings.add("enter", filter=output)` down to and including the `@bindings.add("end", filter=output)` binding with this. Enter in the table is left unbound here; Task 8 binds it to the dialog.

```python
        table = Condition(lambda: self._output_view.table)

        @bindings.add("enter", filter=output & ~table)
        def _next_match(event):
            self._output_view.next_match()

        @bindings.add("f3", filter=output)
        def _find_next(event):
            self._output_view.next_match()

        @bindings.add("s-tab", filter=output)
        @bindings.add("escape", "f3", filter=output)
        def _find_previous(event):
            self._output_view.previous_match()

        @bindings.add("c-r", filter=output)
        def _regex(event):
            self._output_view.toggle_regex()

        @bindings.add("f2", filter=output)
        def _match_case(event):
            self._output_view.toggle_match_case()

        @bindings.add("f4", filter=output)
        def _hide(event):
            self._output_view.toggle_hide()

        @bindings.add("f6", filter=output)
        def _table(event):
            self._output_view.toggle_table()

        # While the table is on the arrows move the bar between the cells, so
        # they no longer scroll the text or move the cursor in the Find line.
        @bindings.add("up", filter=output & table)
        def _bar_up(event):
            self._output_view.select_row(-1)

        @bindings.add("down", filter=output & table)
        def _bar_down(event):
            self._output_view.select_row(1)

        @bindings.add("left", filter=output & table)
        def _bar_left(event):
            self._output_view.select_column(-1)

        @bindings.add("right", filter=output & table)
        def _bar_right(event):
            self._output_view.select_column(1)

        @bindings.add("pageup", filter=output & table)
        def _bar_page_up(event):
            self._output_view.select_page(-1)

        @bindings.add("pagedown", filter=output & table)
        def _bar_page_down(event):
            self._output_view.select_page(1)

        @bindings.add("home", filter=output & table)
        def _bar_first_column(event):
            self._output_view.select_column_edge(False)

        @bindings.add("end", filter=output & table)
        def _bar_last_column(event):
            self._output_view.select_column_edge(True)

        @bindings.add("c-s", filter=output)
        def _save(event):
            self._save_offer = True

        @bindings.add("c-x", filter=output)
        def _stop(event):
            self.stop_run()

        @bindings.add("escape", filter=output)
        def _back(event):
            self._leave_output()

        @bindings.add("up", filter=output & ~table)
        def _scroll_up(event):
            self._output_view.scroll(-1)

        @bindings.add("down", filter=output & ~table)
        def _scroll_down(event):
            self._output_view.scroll(1)

        @bindings.add("pageup", filter=output & ~table)
        def _page_up(event):
            self._output_view.scroll_page(-1)

        @bindings.add("pagedown", filter=output & ~table)
        def _page_down(event):
            self._output_view.scroll_page(1)

        # Home and End move the output rather than the cursor in the Find line.
        @bindings.add("home", filter=output & ~table)
        def _output_home(event):
            self._output_view.scroll_home()

        @bindings.add("end", filter=output & ~table)
        def _output_end(event):
            self._output_view.scroll_end()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui -v`

Expected: OK.

- [ ] **Step 5: Commit and push**

```powershell
git add soqlrunner/tui.py tests/test_tui.py
git commit -m "feat: move the bar with the keys and make F3 find next"
git push origin main
```

---

### Task 8: the cell dialog

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `OutputView.selected_cell()` from Task 5 and `wrap_text` from Task 2.
- Produces: the `cell` view, `open_cell()` and `close_cell()`.

The dialog is a full-screen box like the field picker. A stray key is swallowed by a catch-all binding, the same pattern the save offer uses: prompt_toolkit calls the binding with the fewest `<any>` parts, so the named keys and Ctrl+Q still work while everything else is dropped instead of being typed into the Find line.

- [ ] **Step 1: Write the failing tests**

Add this class to `tests/test_tui.py`:

```python
class CellDialogTest(TuiTestCase):
    RECORDS = '[{"Id": "006", "Name": "First"}, {"Id": "007", "Name": "Second"}]'

    async def table_tui(self, chunks=(), records=None):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        lines = [records if records is not None else self.RECORDS]
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F6, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=lines)),
        )

    async def test_enter_on_a_cell_opens_the_dialog(self):
        tui = await self.table_tui([ENTER])

        self.assertEqual(tui.view, "cell")
        self.assertIn("Id", tui._cell_name())
        self.assertIn("row 1 of 2", tui._cell_name())
        self.assertEqual(tui._cell_value, "006")

    async def test_esc_closes_the_dialog_and_keeps_the_bar(self):
        tui = await self.table_tui([DOWN, ENTER, ESCAPE])

        self.assertEqual(tui.view, "output")
        self.assertEqual(tui.output_view.grid.row_index, 1)

    async def test_enter_closes_the_dialog_too(self):
        tui = await self.table_tui([ENTER, ENTER])

        self.assertEqual(tui.view, "output")

    async def test_a_key_in_the_dialog_is_not_typed_into_the_find_line(self):
        tui = await self.table_tui([ENTER, "x"])

        self.assertEqual(tui.view, "cell")
        self.assertEqual(tui.search_field.text, "")

    async def test_the_arrows_scroll_the_dialog(self):
        long_value = "word " * 400
        records = '[{"Name": "%s"}]' % long_value

        tui = await self.table_tui([ENTER, DOWN, DOWN], records=records)

        self.assertEqual(tui._cell_top, 2)

    async def test_an_empty_cell_says_so(self):
        records = '[{"Id": "006", "Name": ""}]'

        tui = await self.table_tui([RIGHT, ENTER], records=records)

        self.assertEqual(tui._cell_value, "(empty)")

    async def test_enter_without_a_table_does_nothing(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER, ENTER],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=["one", "two"])),
        )

        self.assertEqual(tui.view, "output")
        self.assertFalse(tui.output_view.table)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.CellDialogTest -v`

Expected: FAIL with `AttributeError: 'Tui' object has no attribute '_cell_value'`

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, add this import under `from .outputview import OutputView`:

```python
from .tablegrid import wrap_text
```

Add this state in `__init__`, next to `self._save_offer = False`:

```python
        # The cell dialog: the whole value of the cell under the bar.
        self._cell_title = ""
        self._cell_value = ""
        self._cell_top = 0
        self._cell_height = 1
```

Add the box and the view next to `self.fields_box`:

```python
        self.cell_box = BoxedArea(
            Window(SlicedLines(self._cell_rows)),
            self._cell_name,
            "output",
        )
```

and next to `fields_view = HSplit([...])`:

```python
        cell_view = HSplit(
            [
                self.cell_box,
                Window(FormattedTextControl(self._cell_hint_text), height=1),
            ]
        )
```

Add the container to `root`, after the fields one:

```python
                ConditionalContainer(
                    cell_view, filter=Condition(lambda: self._view == "cell")
                ),
```

Add these methods after `_output_hint_text`:

```python
    def _cell_name(self) -> str:
        return self._cell_title

    def _cell_hint_text(self) -> StyleAndTextTuples:
        return [
            (
                "class:hint",
                " Up/Down scroll   PgUp/PgDn page   Enter or Esc close",
            )
        ]

    def _cell_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        # The pane's own size is only known here, so it is kept for the page
        # keys, and the top is clamped to what the wrapped value holds.
        self._cell_height = max(1, height)
        lines = wrap_text(self._cell_value, max(1, width))
        most = max(len(lines) - self._cell_height, 0)
        self._cell_top = min(max(self._cell_top, 0), most)
        return [
            [("", line)]
            for line in lines[self._cell_top : self._cell_top + self._cell_height]
        ]

    def open_cell(self) -> None:
        """Enter on a cell of the table: show its whole value."""
        cell = self._output_view.selected_cell()
        if cell is None:
            return
        self._cell_title, self._cell_value = cell
        self._cell_top = 0
        self._view = "cell"

    def close_cell(self) -> None:
        """Leave the dialog; the bar stays where it was."""
        self._view = "output"
        self.app.layout.focus(self.search_field)

    def _move_cell(self, step: int) -> None:
        self._cell_top = max(0, self._cell_top + step)

    def _page_cell(self, direction: int) -> None:
        self._cell_top = max(0, self._cell_top + direction * self._cell_height)
```

In `_build_key_bindings`, add the table Enter binding right after `_next_match`:

```python
        @bindings.add("enter", filter=output & table)
        def _open_cell(event):
            self.open_cell()
```

and add the dialog bindings after the field picker ones, before the save offer:

```python
        # The cell dialog. The catch-all keeps every other key out of the
        # Find line while the dialog is open; the named keys below still win.
        cell = Condition(lambda: self._view == "cell")

        @bindings.add("up", filter=cell)
        def _cell_up(event):
            self._move_cell(-1)

        @bindings.add("down", filter=cell)
        def _cell_down(event):
            self._move_cell(1)

        @bindings.add("pageup", filter=cell)
        def _cell_page_up(event):
            self._page_cell(-1)

        @bindings.add("pagedown", filter=cell)
        def _cell_page_down(event):
            self._page_cell(1)

        @bindings.add("enter", filter=cell)
        @bindings.add("escape", filter=cell)
        def _cell_close(event):
            self.close_cell()

        @bindings.add("<any>", filter=cell)
        def _cell_ignore(event):
            pass
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui -v`

Expected: OK.

- [ ] **Step 5: Commit and push**

```powershell
git add soqlrunner/tui.py tests/test_tui.py
git commit -m "feat: open the whole value of a cell in a dialog"
git push origin main
```

---

### Task 9: the README and the final checks

**Files:**
- Modify: `README.md`
- Modify: none expected after that.

**Interfaces:**
- Consumes: the whole suite.
- Produces: nothing.

- [ ] **Step 1: Update the output view keys**

In `README.md`, replace these three rows of the output view key table:

```markdown
| typing in the search line | searches the output as you type |
| Enter / Shift+Tab | next / previous match |
| F2 / F3 / F4 | match case, regex, hide non-matching lines |
```

with these:

```markdown
| typing in the search line | searches the output as you type |
| Enter | next match in the text view; opens the cell under the bar in the table |
| F3 / Shift+F3 | next / previous match; Shift+Tab also goes back |
| F2 / Ctrl+R / F4 | match case, regex, hide non-matching lines |
```

and replace these three rows:

```markdown
| Up / Down / PageUp / PageDown | scrolls |
| Home / End | top or bottom of the output; Home stops following the tail |
| Left / Right | scrolls the table sideways, 8 columns a press, while the table is on |
```

with these:

```markdown
| Up / Down / PageUp / PageDown | scrolls the text; moves the bar between rows in the table |
| Home / End | top or bottom of the text; first or last column in the table |
| Left / Right | moves the bar between columns while the table is on |
```

- [ ] **Step 2: Update the prose about the table**

Replace this paragraph:

```markdown
The table shows one column per top-level field that is not an object or a
list, so a Salesforce record's `attributes` block is left out. The search and
the scrolling work on the table while it is on.
```

with this:

```markdown
The table shows one column per top-level field that is not an object or a
list, so a Salesforce record's `attributes` block is left out. A column is
drawn at most 30 wide, and a cell that does not fit shows its first 29
characters then `>`. The whole value is kept: the search looks at all of it,
the dialog shows all of it, and the CSV writes all of it.

A selection bar sits on one cell. The arrow keys move it, PageUp and PageDown
move it a screen of rows, and Home and End jump to the first or last column of
the row. The pane scrolls just far enough to keep the whole cell on screen,
down and sideways. The selected cell is drawn reversed and the head of its
column is marked the same way.

Enter on a cell opens a full-screen box titled with the column name, `row N of
M` and how many characters the value holds, where M counts the data rows of
the table. The value is wrapped to the box and scrolls with Up, Down, PageUp
and PageDown. Enter or Esc closes it and leaves the bar where it was. An empty
cell shows `(empty)`.

F3 moves to the next match and Shift+F3 to the previous one, and the bar lands
on the cell holding it; a match hidden past column 30 is still found. The
column names are not searched. With no search running F3 and Shift+F3 do
nothing. Shift+Tab goes back as well, because not every terminal reports Shift
with a function key.
```

Then replace this sentence:

```markdown
before or after the JSON is ignored. While the table is on, Left and Right
move the table instead of the cursor in the search line; press F6 to get the
cursor back.
```

with this:

```markdown
before or after the JSON is ignored. While the table is on, the arrow keys
move the bar instead of the cursor in the search line; press F6 to get the
cursor back.
```

and replace this paragraph:

```markdown
The right of the output box's top border shows where you are: `lines 7-35 of
102   34%   bottom` in the text view and `rows 7-35 of 40` in the table, which
counts data rows only. The word is `top`, `bottom` or `following`, the percent
is the last row on screen over the total, and `col +16` appears when the table
is scrolled sideways. The total counts the rows being shown.
```

with this:

```markdown
The right of the output box's top border shows where you are: `lines 7-35 of
102   34%   bottom` in the text view and `rows 7-35 of 40   cols 3-6 of 12` in
the table, which counts data rows only. The word is `top`, `bottom` or
`following`, and the percent is the last row on screen over the total. The
total counts the rows being shown. A narrow border drops the columns before
the rows.
```

- [ ] **Step 3: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK with 7 skips (the Windows console input cases).

- [ ] **Step 4: Check the line endings of every file touched**

Run: `python -c "import pathlib,sys; bad=[p for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tablegrid.py soqlrunner/outputview.py soqlrunner/tui.py soqlrunner/console_input.py tests/test_tablegrid.py tests/test_outputview.py tests/test_tui.py tests/test_console_input.py README.md`

Expected: prints `CR byte in: []` and exits 0.

- [ ] **Step 5: Check the tree**

Run: `git status -sb`

Expected: `## main...origin/main` with nothing to commit, because each task pushed its own commit.

- [ ] **Step 6: Commit the README and push**

```powershell
git add README.md
git commit -m "docs: describe the table bar, the cell dialog and the new find keys"
git push origin main
```

- [ ] **Step 7: Report to the caller**

Report the suite count, the 30 column cap with the `>` mark, the bar moving between cells with the pane following it, the dialog opening on Enter, F3 / Shift+F3 stepping through matches with Ctrl+R toggling regex, that the CSV still writes the full values, and that no real terminal has been looked at by machine.
